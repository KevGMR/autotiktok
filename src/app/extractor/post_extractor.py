from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from urllib.parse import urlparse

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


@dataclass(slots=True)
class CandidatePost:
    post_id: str
    post_url: str
    description: str
    created_at: datetime | None
    author_handle: str


def wait_for_account_page_ready(
    page: Page,
    timeout_ms: int = 30_000,
) -> str | None:
    candidates_selector = "a[href*='/video/']"
    try:
        page.wait_for_selector(candidates_selector, timeout=timeout_ms)
        return None
    except PlaywrightTimeoutError:
        return detect_block_reason(page)


def detect_block_reason(page: Page) -> str | None:
    body_text = page.locator("body").inner_text().lower()
    checks = {
        "login_required": [
            "log in",
            "sign up to continue",
            "continue as guest",
        ],
        "challenge_or_captcha": ["captcha", "verify", "are you a human"],
        "not_found_or_empty": ["couldn't find this account", "no videos yet"],
    }
    for reason, markers in checks.items():
        if any(marker in body_text for marker in markers):
            return reason
    return None


def extract_candidates_from_page(
    page: Page,
    account_url: str,
    max_items: int = 10,
) -> list[CandidatePost]:
    hrefs = _collect_video_hrefs(page)
    count = min(len(hrefs), max_items)

    candidates: list[CandidatePost] = []
    seen: set[str] = set()

    for index in range(count):
        href = hrefs[index]
        if href.startswith("/"):
            href = f"https://www.tiktok.com{href}"
        if "/video/" not in href:
            continue

        post_id = href.rstrip("/").split("/video/")[-1].split("?")[0]
        if not post_id or post_id in seen:
            continue
        seen.add(post_id)

        candidates.append(
            CandidatePost(
                post_id=post_id,
                post_url=href,
                description="",
                created_at=None,
                author_handle=extract_handle(account_url),
            )
        )

    return candidates


def _collect_video_hrefs(page: Page) -> list[str]:
    selectors = [
        "a[href*='/video/']",
        "div[data-e2e='user-post-item'] a[href]",
        "a[data-e2e='user-post-item']",
    ]

    hrefs: list[str] = []
    for selector in selectors:
        nodes = page.locator(selector)
        for index in range(nodes.count()):
            href = nodes.nth(index).get_attribute("href")
            if href and "/video/" in href:
                hrefs.append(href)

    if not hrefs:
        html = page.content()
        hrefs.extend(
            re.findall(r"https://www\.tiktok\.com/@[^\"']+/video/\d+", html)
        )
        hrefs.extend(re.findall(r"/@@?[^\"']+/video/\d+", html))

    unique: list[str] = []
    seen: set[str] = set()
    for href in hrefs:
        if href in seen:
            continue
        seen.add(href)
        unique.append(href)
    return unique


def extract_description_and_comments(
    page: Page,
    comment_limit: int,
) -> tuple[str, list[str]]:
    description = _extract_description(page)
    comments = _extract_comments(page, comment_limit)
    return description, comments


def extract_description(page: Page) -> str:
    return _extract_description(page)


def extract_comments(page: Page, comment_limit: int) -> list[str]:
    return _extract_comments(page, comment_limit)


def _extract_description(page: Page) -> str:
    selectors = [
        "h1[data-e2e='browse-video-desc']",
        "div[data-e2e='browse-video-desc']",
        "span[data-e2e='browse-video-desc']",
        "h2[data-e2e='video-desc']",
    ]
    for selector in selectors:
        node = page.locator(selector).first
        if node.count() > 0:
            text = node.inner_text().strip()
            if text:
                return text

    meta_selectors = [
        "meta[property='og:description']",
        "meta[name='description']",
    ]
    for selector in meta_selectors:
        node = page.locator(selector).first
        if node.count() > 0:
            content = node.get_attribute("content")
            if content:
                cleaned = content.strip()
                if cleaned:
                    return cleaned

    body_text = page.locator("body").inner_text().strip()
    if body_text:
        for line in body_text.splitlines():
            cleaned = line.strip()
            if cleaned and len(cleaned) > 20:
                return cleaned
    return ""


def _extract_comments(page: Page, comment_limit: int) -> list[str]:
    selectors = [
        "p[data-e2e='comment-level-1']",
        "div[data-e2e='comment-level-1'] p",
        "div[class*='CommentText']",
    ]

    comments: list[str] = []
    seen: set[str] = set()

    for _ in range(4):
        for selector in selectors:
            nodes = page.locator(selector)
            for index in range(nodes.count()):
                text = nodes.nth(index).inner_text().strip()
                if not text or text in seen:
                    continue
                seen.add(text)
                comments.append(text)
                if len(comments) >= comment_limit:
                    return comments
        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(800)

    return comments[:comment_limit]


def extract_handle(account_url: str) -> str:
    if "@" in account_url:
        handle = account_url.split("@", maxsplit=1)[-1]
        return handle.split("?")[0].strip("/")

    parsed = urlparse(account_url)
    path_parts = [part for part in parsed.path.split("/") if part]
    if path_parts:
        return path_parts[-1]

    if "@" not in account_url:
        return "unknown"
    return account_url
