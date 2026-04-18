from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.storage.results_repo import ResultsRepository

app = FastAPI(title="TikTok Monitor Dashboard")
templates = Jinja2Templates(directory="src/app/dashboard/templates")


def _repo() -> ResultsRepository:
    settings = get_settings()
    return ResultsRepository(str(settings.result_db_path))


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    repo = _repo()
    runs = repo.list_recent_runs(limit=20)
    posts = repo.list_recent_posts(limit=100)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"runs": runs, "posts": posts},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
