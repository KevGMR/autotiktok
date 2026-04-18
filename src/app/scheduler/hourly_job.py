from __future__ import annotations

import argparse
import atexit
import logging
from threading import Lock

from apscheduler.schedulers.blocking import BlockingScheduler

from app.analyzer.video_analyzer import VideoAnalyzer
from app.config import get_settings
from app.monitor.tiktok_monitor import TikTokMonitorService
from app.storage.results_repo import ResultsRepository
from app.storage.state_store import StateStore

logger = logging.getLogger(__name__)
_run_lock = Lock()
_runtime: dict[str, TikTokMonitorService | None] = {"service": None}


def build_service() -> TikTokMonitorService:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO)
    )
    state_store = StateStore(str(settings.state_db_path))
    results_repo = ResultsRepository(str(settings.result_db_path))
    analyzer = VideoAnalyzer(
        settings.download_dir,
        settings.whisper_model,
        settings.enable_transcription,
    )
    return TikTokMonitorService(settings, state_store, results_repo, analyzer)


def get_service() -> TikTokMonitorService:
    service = _runtime["service"]
    if service is None:
        service = build_service()
        _runtime["service"] = service
    return service


def shutdown_service() -> None:
    service = _runtime["service"]
    if service is None:
        return
    service.shutdown()
    _runtime["service"] = None


def run_once() -> None:
    if not _run_lock.acquire(blocking=False):
        logger.warning(
            "Skipping run because previous run is still in progress"
        )
        return

    try:
        service = get_service()
        result, _posts = service.run_once()
        logger.info(
            "Run completed: status=%s processed=%s",
            result.status,
            result.processed,
        )
    finally:
        _run_lock.release()


def run_scheduler() -> None:
    settings = get_settings()
    scheduler = BlockingScheduler()
    scheduler.add_job(
        run_once,
        "interval",
        minutes=settings.poll_interval_minutes,
        max_instances=1,
    )
    logger.info(
        "Starting scheduler with interval=%s minutes",
        settings.poll_interval_minutes,
    )
    run_once()
    try:
        scheduler.start()
    finally:
        shutdown_service()


def main() -> None:
    parser = argparse.ArgumentParser(description="Hourly TikTok monitor")
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Run one cycle and exit",
    )
    args = parser.parse_args()

    if args.run_once:
        try:
            run_once()
        finally:
            shutdown_service()
    else:
        run_scheduler()


atexit.register(shutdown_service)


if __name__ == "__main__":
    main()
