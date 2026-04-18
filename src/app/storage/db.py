from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def make_session_factory(db_path: Path) -> sessionmaker:
    engine = create_engine(f"sqlite:///{db_path}", future=True)
    return sessionmaker(bind=engine, future=True, expire_on_commit=False)
