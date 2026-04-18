from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    tiktok_page_url: str
    poll_interval_minutes: int = 60
    comment_limit: int = 25
    headless: bool = True
    result_db_path: Path = Path("data/results.sqlite")
    state_db_path: Path = Path("data/state.sqlite")
    download_dir: Path = Path("data/downloads")
    whisper_model: str = "base"
    enable_transcription: bool = False
    persistent_browser: bool = False
    max_videos_per_run: int = 3
    log_level: str = "INFO"
    tiktok_session_mode: Literal["none", "storage_state", "cookies"] = "none"
    tiktok_storage_state_path: Path | None = None
    tiktok_cookies_path: Path | None = None
    tiktok_session_strict: bool = False
    tiktok_manual_verification_enabled: bool = False
    tiktok_manual_verification_timeout_seconds: int = 180
    tiktok_manual_verification_poll_ms: int = 1000
    tiktok_manual_verification_on_posts: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    project_root = Path(__file__).resolve().parents[2]

    if not settings.result_db_path.is_absolute():
        settings.result_db_path = project_root / settings.result_db_path
    if not settings.state_db_path.is_absolute():
        settings.state_db_path = project_root / settings.state_db_path
    if not settings.download_dir.is_absolute():
        settings.download_dir = project_root / settings.download_dir
    if (
        settings.tiktok_storage_state_path
        and not settings.tiktok_storage_state_path.is_absolute()
    ):
        settings.tiktok_storage_state_path = (
            project_root / settings.tiktok_storage_state_path
        )
    if (
        settings.tiktok_cookies_path
        and not settings.tiktok_cookies_path.is_absolute()
    ):
        settings.tiktok_cookies_path = (
            project_root / settings.tiktok_cookies_path
        )

    settings.result_db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.state_db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.download_dir.mkdir(parents=True, exist_ok=True)
    return settings
