from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from app.analyzer.video_analyzer import VideoAnalyzer
from app.config import Settings
from app.extractor.post_extractor import (
    detect_block_reason,
    extract_candidates_from_page,
    extract_comments,
    extract_description,
    wait_for_account_page_ready,
)
from app.models import PostSummary, RunResult
from app.storage.results_repo import ResultsRepository
from app.storage.state_store import StateStore

logger = logging.getLogger(__name__)


class TikTokMonitorService:
    def __init__(
        self,
        settings: Settings,
        state_store: StateStore,
        results_repo: ResultsRepository,
        analyzer: VideoAnalyzer,
    ):
        self.settings = settings
        self.state_store = state_store
        self.results_repo = results_repo
        self.analyzer = analyzer
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def run_once(self) -> tuple[RunResult, list[PostSummary]]:
        started_at = datetime.now(timezone.utc)
        collected: list[PostSummary] = []
        status = "success"
        error_message: str | None = None
        run_id: int | None = None
        diag = {
            "candidates_found": 0,
            "seen_skipped": 0,
            "open_failed": 0,
            "processed_new": 0,
            "block_reason": "none",
        }

        try:
            run_id = self.results_repo.create_run(
                RunResult(
                    started_at=started_at,
                    ended_at=started_at,
                    status="running",
                    processed=0,
                    new_posts=0,
                    error_message=None,
                )
            )
            if self.settings.persistent_browser:
                page = self._get_or_create_page()
                error_message = self._collect_posts(
                    page,
                    run_id,
                    collected,
                    diag,
                )
            else:
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        headless=self.settings.headless
                    )
                    context = self._build_context(browser)
                    page = context.new_page()
                    error_message = self._collect_posts(
                        page,
                        run_id,
                        collected,
                        diag,
                    )
                    context.close()
                    browser.close()
        except (PlaywrightError, OSError, RuntimeError, ValueError) as exc:
            status = "failed"
            error_message = str(exc)

        ended_at = datetime.now(timezone.utc)
        run_result = RunResult(
            started_at=started_at,
            ended_at=ended_at,
            status=status,
            processed=len(collected),
            new_posts=len(collected),
            error_message=error_message,
        )
        if run_id is not None:
            self.results_repo.finalize_run(run_id, run_result)
        else:
            self.results_repo.save_run(run_result, collected)
        return run_result, collected

    def shutdown(self) -> None:
        self._close_persistent_resources()

    def _get_or_create_page(self):
        if self._page is not None:
            try:
                if not self._page.is_closed():
                    return self._page
            except PlaywrightError:
                pass
            self._close_persistent_resources()

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.settings.headless
        )
        self._context = self._build_context(self._browser)
        self._page = self._context.new_page()
        logger.info("Persistent browser session initialized")
        return self._page

    def _collect_posts(
        self,
        page,
        run_id: int,
        collected: list[PostSummary],
        diag: dict[str, Any],
    ) -> str | None:
        page.goto(
            self.settings.tiktok_page_url,
            wait_until="domcontentloaded",
            timeout=45_000,
        )
        page.wait_for_timeout(2500)

        block_reason = wait_for_account_page_ready(
            page,
            timeout_ms=20_000,
        )
        if block_reason:
            diag["block_reason"] = block_reason
            logger.warning(
                "TikTok page may be blocked: %s",
                block_reason,
            )
            if self._wait_for_manual_verification(
                page,
                phase="account",
                block_reason=block_reason,
            ):
                diag["block_reason"] = "none"

        candidates = extract_candidates_from_page(
            page,
            self.settings.tiktok_page_url,
            max_items=self.settings.max_videos_per_run * 4,
        )
        diag["candidates_found"] = len(candidates)

        for candidate in candidates:
            if len(collected) >= self.settings.max_videos_per_run:
                break
            if self.state_store.is_seen(candidate.post_id):
                diag["seen_skipped"] += 1
                continue

            opened = self._safe_open(page, candidate.post_url)
            if not opened:
                diag["open_failed"] += 1
                continue

            post_block_reason = detect_block_reason(page)
            if post_block_reason:
                diag["block_reason"] = post_block_reason
                logger.warning(
                    "Post page indicates block/challenge: %s",
                    post_block_reason,
                )
                if self._wait_for_manual_verification(
                    page,
                    phase="post",
                    block_reason=post_block_reason,
                ):
                    diag["block_reason"] = "none"

            description = extract_description(page)
            draft_summary = PostSummary(
                post_id=candidate.post_id,
                post_url=candidate.post_url,
                author_handle=candidate.author_handle,
                description=description,
                product_name="",
                created_at=candidate.created_at,
                comments=[],
                keypoints=[],
                transcript="",
            )
            post_row_id = self.results_repo.save_post_draft(
                run_id,
                draft_summary,
            )

            comments = extract_comments(
                page,
                self.settings.comment_limit,
            )
            transcript, keypoints, product_name = self.analyzer.analyze(
                candidate.post_url,
                description,
                comments,
            )

            summary = PostSummary(
                post_id=candidate.post_id,
                post_url=candidate.post_url,
                author_handle=candidate.author_handle,
                description=description,
                product_name=product_name,
                created_at=candidate.created_at,
                comments=comments,
                keypoints=keypoints,
                transcript=transcript,
            )
            self.results_repo.update_post(post_row_id, summary)
            collected.append(summary)
            diag["processed_new"] += 1
            self.state_store.mark_seen(
                candidate.post_id,
                self.settings.tiktok_page_url,
            )

        if not collected:
            error_message = (
                "No new posts processed; "
                f"candidates_found={diag['candidates_found']}, "
                f"seen_skipped={diag['seen_skipped']}, "
                f"open_failed={diag['open_failed']}, "
                f"block_reason={diag['block_reason']}"
            )
            logger.info(error_message)
            return error_message
        return None

    def _close_persistent_resources(self) -> None:
        if self._context is not None:
            try:
                self._context.close()
            except PlaywrightError:
                pass
        elif self._browser is not None:
            try:
                self._browser.close()
            except PlaywrightError:
                pass

        if self._playwright is not None:
            try:
                self._playwright.stop()
            except PlaywrightError:
                pass

        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    @staticmethod
    def _safe_open(page, url: str) -> bool:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(3000)
            return True
        except PlaywrightTimeoutError:
            try:
                page.goto(url, wait_until="load", timeout=60_000)
                page.wait_for_timeout(3000)
                return True
            except PlaywrightTimeoutError:
                return False

    def _build_context(self, browser):
        mode = self.settings.tiktok_session_mode
        context_kwargs: dict[str, Any] = {}

        if mode == "storage_state":
            storage_path = self.settings.tiktok_storage_state_path
            if storage_path and storage_path.exists():
                context_kwargs["storage_state"] = str(storage_path)
                logger.info("Using Playwright storage state: %s", storage_path)
            else:
                message = (
                    "Session mode=storage_state but storage state file is "
                    f"missing: {storage_path}"
                )
                if self.settings.tiktok_session_strict:
                    raise ValueError(message)
                logger.warning("%s; continuing unauthenticated", message)

        elif mode == "cookies":
            cookies_path = self.settings.tiktok_cookies_path
            if cookies_path and cookies_path.exists():
                logger.info("Using cookies file: %s", cookies_path)
            else:
                message = (
                    "Session mode=cookies but cookies file is missing: "
                    f"{cookies_path}"
                )
                if self.settings.tiktok_session_strict:
                    raise ValueError(message)
                logger.warning("%s; continuing unauthenticated", message)

        elif mode != "none":
            raise ValueError(f"Unsupported TIKTOK_SESSION_MODE: {mode}")

        context = browser.new_context(**context_kwargs)

        if mode == "cookies":
            cookies_path = self.settings.tiktok_cookies_path
            if cookies_path and cookies_path.exists():
                cookies = self._load_cookies(cookies_path)
                if cookies:
                    context.add_cookies(cookies)
                    logger.info(
                        "Loaded %s cookies into browser context",
                        len(cookies),
                    )
                elif self.settings.tiktok_session_strict:
                    raise ValueError(
                        "No valid cookies found in cookies file while "
                        "strict mode "
                        "is enabled"
                    )

        return context

    def _wait_for_manual_verification(
        self,
        page,
        phase: str,
        block_reason: str,
    ) -> bool:
        if not self.settings.tiktok_manual_verification_enabled:
            return False
        if self.settings.headless:
            logger.warning(
                "Manual verification is enabled but HEADLESS=true; skipping "
                "manual wait"
            )
            return False
        if block_reason not in {"challenge_or_captcha", "login_required"}:
            return False
        if (
            phase == "post"
            and not self.settings.tiktok_manual_verification_on_posts
        ):
            return False

        timeout_ms = (
            self.settings.tiktok_manual_verification_timeout_seconds * 1000
        )
        poll_ms = self.settings.tiktok_manual_verification_poll_ms
        elapsed = 0

        logger.info(
            "Manual verification window started (%ss) on %s page; "
            "complete slider challenge now",
            self.settings.tiktok_manual_verification_timeout_seconds,
            phase,
        )

        while elapsed < timeout_ms:
            current_reason = wait_for_account_page_ready(
                page,
                timeout_ms=poll_ms,
            )
            if current_reason is None:
                logger.info("Manual verification completed on %s page", phase)
                return True
            if current_reason not in {
                "challenge_or_captcha",
                "login_required",
            }:
                logger.info(
                    "Block reason changed to '%s' on %s page",
                    current_reason,
                    phase,
                )
                return False
            page.wait_for_timeout(poll_ms)
            elapsed += poll_ms

        logger.warning(
            "Manual verification timed out after %ss on %s page",
            self.settings.tiktok_manual_verification_timeout_seconds,
            phase,
        )
        return False

    @staticmethod
    def _load_cookies(cookies_path: Path) -> list[dict[str, Any]]:
        with cookies_path.open("r", encoding="utf-8") as file:
            payload = json.load(file)

        raw_cookies: list[dict[str, Any]]
        if (
            isinstance(payload, dict)
            and isinstance(payload.get("cookies"), list)
        ):
            raw_cookies = payload["cookies"]
        elif isinstance(payload, list):
            raw_cookies = payload
        else:
            return []

        required_fields = {"name", "value", "domain", "path"}
        normalized: list[dict[str, Any]] = []
        for cookie in raw_cookies:
            if not isinstance(cookie, dict):
                continue
            if not required_fields.issubset(cookie):
                continue

            entry = {
                "name": cookie["name"],
                "value": cookie["value"],
                "domain": cookie["domain"],
                "path": cookie.get("path", "/"),
            }
            if "expires" in cookie and isinstance(
                cookie["expires"],
                (int, float),
            ):
                entry["expires"] = float(cookie["expires"])
            if "httpOnly" in cookie:
                entry["httpOnly"] = bool(cookie["httpOnly"])
            if "secure" in cookie:
                entry["secure"] = bool(cookie["secure"])
            if cookie.get("sameSite") in {"Strict", "Lax", "None"}:
                entry["sameSite"] = cookie["sameSite"]
            normalized.append(entry)

        return normalized
