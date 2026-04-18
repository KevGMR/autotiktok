from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class PostSummary:
    post_id: str
    post_url: str
    author_handle: str
    description: str
    product_name: str
    created_at: datetime | None
    comments: list[str]
    keypoints: list[str]
    transcript: str


@dataclass(slots=True)
class RunResult:
    started_at: datetime
    ended_at: datetime
    status: str
    processed: int
    new_posts: int
    error_message: str | None = None
