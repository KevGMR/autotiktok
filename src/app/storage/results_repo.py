from __future__ import annotations

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    inspect,
    create_engine,
    desc,
    insert,
    text,
    select,
    update,
)

from app.models import PostSummary, RunResult

metadata = MetaData()

runs = Table(
    "runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DateTime, nullable=False),
    Column("ended_at", DateTime, nullable=False),
    Column("status", String(32), nullable=False),
    Column("processed", Integer, nullable=False),
    Column("new_posts", Integer, nullable=False),
    Column("error_message", Text, nullable=True),
)

posts = Table(
    "posts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer, nullable=False),
    Column("post_id", String(128), nullable=False),
    Column("post_url", String(1024), nullable=False),
    Column("author_handle", String(255), nullable=False),
    Column("description", Text, nullable=False),
    Column("product_name", Text, nullable=False, default=""),
    Column("created_at", DateTime, nullable=True),
    Column("comments", Text, nullable=False),
    Column("keypoints", Text, nullable=False),
    Column("transcript", Text, nullable=False),
    Column("status", String(32), nullable=False),
)


class ResultsRepository:
    def __init__(self, db_path: str):
        self._engine = create_engine(f"sqlite:///{db_path}", future=True)
        metadata.create_all(self._engine)
        self._ensure_columns()

    def _ensure_columns(self) -> None:
        inspector = inspect(self._engine)
        existing_columns = {
            column["name"] for column in inspector.get_columns("posts")
        }
        with self._engine.begin() as conn:
            if "status" not in existing_columns:
                conn.execute(text("ALTER TABLE posts ADD COLUMN status TEXT"))
                conn.execute(
                    text(
                        "UPDATE posts SET status = 'enriched' "
                        "WHERE status IS NULL"
                    )
                )
            if "product_name" not in existing_columns:
                conn.execute(
                    text("ALTER TABLE posts ADD COLUMN product_name TEXT")
                )
                conn.execute(
                    text(
                        "UPDATE posts SET product_name = '' "
                        "WHERE product_name IS NULL"
                    )
                )

    def create_run(
        self,
        run_result: RunResult,
    ) -> int:
        with self._engine.begin() as conn:
            run_id = conn.execute(
                insert(runs).values(
                    started_at=run_result.started_at,
                    ended_at=run_result.started_at,
                    status="running",
                    processed=0,
                    new_posts=0,
                    error_message=None,
                )
            ).inserted_primary_key[0]

        return run_id

    def finalize_run(self, run_id: int, run_result: RunResult) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                update(runs)
                .where(runs.c.id == run_id)
                .values(
                    started_at=run_result.started_at,
                    ended_at=run_result.ended_at,
                    status=run_result.status,
                    processed=run_result.processed,
                    new_posts=run_result.new_posts,
                    error_message=run_result.error_message,
                )
            )

    def save_post_draft(
        self,
        run_id: int,
        post_summary: PostSummary,
    ) -> int:
        with self._engine.begin() as conn:
            post_id = conn.execute(
                insert(posts).values(
                    run_id=run_id,
                    post_id=post_summary.post_id,
                    post_url=post_summary.post_url,
                    author_handle=post_summary.author_handle,
                    description=post_summary.description,
                    product_name=post_summary.product_name,
                    created_at=post_summary.created_at,
                    comments="",
                    keypoints="",
                    transcript="",
                    status="draft",
                )
            ).inserted_primary_key[0]

        return post_id

    def update_post(
        self,
        post_row_id: int,
        post_summary: PostSummary,
        status: str = "enriched",
    ) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                update(posts)
                .where(posts.c.id == post_row_id)
                .values(
                    post_url=post_summary.post_url,
                    author_handle=post_summary.author_handle,
                    description=post_summary.description,
                    product_name=post_summary.product_name,
                    created_at=post_summary.created_at,
                    comments="\n".join(post_summary.comments),
                    keypoints="\n".join(post_summary.keypoints),
                    transcript=post_summary.transcript,
                    status=status,
                )
            )

    def save_run(
        self,
        run_result: RunResult,
        post_summaries: list[PostSummary],
    ) -> int:
        run_id = self.create_run(run_result)
        for item in post_summaries:
            post_row_id = self.save_post_draft(run_id, item)
            self.update_post(post_row_id, item)
        self.finalize_run(run_id, run_result)
        return run_id

    def list_recent_runs(self, limit: int = 20) -> list[dict]:
        with self._engine.connect() as conn:
            statement = (
                select(runs)
                .order_by(desc(runs.c.started_at))
                .limit(limit)
            )
            rows = conn.execute(statement).mappings().all()
            return [dict(row) for row in rows]

    def list_recent_posts(self, limit: int = 50) -> list[dict]:
        with self._engine.connect() as conn:
            statement = select(posts).order_by(desc(posts.c.id)).limit(limit)
            rows = conn.execute(statement).mappings().all()
            return [dict(row) for row in rows]
