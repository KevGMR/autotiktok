from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    create_engine,
    insert,
    select,
    update,
)


metadata = MetaData()
seen_posts = Table(
    "seen_posts",
    metadata,
    Column("post_id", String(255), primary_key=True),
    Column("first_seen_at", DateTime(), nullable=False),
    Column("source_url", String(1024), nullable=False),
)


class StateStore:
    def __init__(self, db_path: str):
        self._engine = create_engine(f"sqlite:///{db_path}", future=True)
        metadata.create_all(self._engine)

    def is_seen(self, post_id: str) -> bool:
        with self._engine.connect() as conn:
            statement = select(seen_posts.c.post_id).where(
                seen_posts.c.post_id == post_id
            )
            result = conn.execute(statement).first()
            return result is not None

    def mark_seen(self, post_id: str, source_url: str) -> None:
        now = datetime.utcnow()
        with self._engine.begin() as conn:
            statement = select(seen_posts.c.post_id).where(
                seen_posts.c.post_id == post_id
            )
            existing = conn.execute(statement).first()
            if existing:
                conn.execute(
                    update(seen_posts)
                    .where(seen_posts.c.post_id == post_id)
                    .values(first_seen_at=now, source_url=source_url)
                )
            else:
                conn.execute(
                    insert(seen_posts).values(
                        post_id=post_id,
                        first_seen_at=now,
                        source_url=source_url,
                    )
                )
