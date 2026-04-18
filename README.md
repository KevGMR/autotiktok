# Auto TikTok Monitor

Monitors a specific public TikTok page every hour, detects new posts, extracts description + comments, optionally analyzes video audio, and serves results in a dashboard.

## Features

- Hourly polling of one TikTok account page
- New-post deduplication via local state DB
- Per-post extraction: description + top comments
- Optional video audio transcription with Whisper
- Key point generation from transcript + description + comments
- Dashboard showing recent runs and posts

## Setup (Linux)

```bash
cd /home/kev/Code/auto-tiktok
python -m venv .venv
source .venv/bin/activate
pip install -e .
python -m playwright install chromium
cp .env.example .env
```

## Run the app (quick start)

1. Configure `.env` (minimum recommended local settings):

```dotenv
HEADLESS=false
PERSISTENT_BROWSER=true
ENABLE_TRANSCRIPTION=false
```

2. Start the monitor scheduler (Terminal 1):

```bash
.venv/bin/python -m app.scheduler.hourly_job
```

3. Start the dashboard (Terminal 2):

```bash
.venv/bin/uvicorn app.dashboard.main:app --reload --port 8000
```

4. Open `http://127.0.0.1:8000` to view runs and posts.

For a one-time collection instead of continuous hourly monitoring:

```bash
.venv/bin/python -m app.scheduler.hourly_job --run-once
```

## Run monitor

Single run:

```bash
.venv/bin/python -m app.scheduler.hourly_job --run-once
```

Continuous hourly scheduler:

```bash
.venv/bin/python -m app.scheduler.hourly_job
```

## Run dashboard

```bash
.venv/bin/uvicorn app.dashboard.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## Notes

- TikTok anti-bot protections may require retries or browser tuning.
- Extraction selectors can change over time and may need updates.
- Default keypoint generation is heuristic and local (no external LLM API).

### Optional session loading

If TikTok shows a login/challenge page, you can keep the same hourly scheduler and add an optional session source.

- `TIKTOK_SESSION_MODE=none|storage_state|cookies`
- `TIKTOK_STORAGE_STATE_PATH=...` (when mode is `storage_state`)
- `TIKTOK_COOKIES_PATH=...` (when mode is `cookies`)
- `TIKTOK_SESSION_STRICT=true|false`

Examples:

```dotenv
TIKTOK_SESSION_MODE=storage_state
TIKTOK_STORAGE_STATE_PATH=data/tiktok_storage_state.json
TIKTOK_SESSION_STRICT=true
```

```dotenv
TIKTOK_SESSION_MODE=cookies
TIKTOK_COOKIES_PATH=data/tiktok_cookies.json
TIKTOK_SESSION_STRICT=false
```

When strict mode is `false`, missing/invalid session files log a warning and continue unauthenticated.
When strict mode is `true`, the run fails fast with a clear error.

### Description-only mode (no download)

By default, the monitor runs in description-only mode and does not download TikTok videos.

- `ENABLE_TRANSCRIPTION=false` skips video download and Whisper transcription.
- `ENABLE_TRANSCRIPTION=true` enables the previous behavior (download + transcription).

Example:

```dotenv
ENABLE_TRANSCRIPTION=false
```

### Persistent browser mode (reduce re-verification)

To keep the same browser window open across hourly runs, enable:

```dotenv
HEADLESS=false
PERSISTENT_BROWSER=true
```

With this mode, the scheduler reuses one Playwright browser/context/page instead of recreating it every run. This usually avoids solving the TikTok challenge every hour.

If you stop and restart the scheduler process, TikTok may still ask for verification again unless you also use `TIKTOK_SESSION_MODE=storage_state` or `cookies`.

### Manual slider verification window

If TikTok shows a slider challenge, keep `HEADLESS=false` and enable:

```dotenv
TIKTOK_MANUAL_VERIFICATION_ENABLED=true
TIKTOK_MANUAL_VERIFICATION_TIMEOUT_SECONDS=180
TIKTOK_MANUAL_VERIFICATION_POLL_MS=1000
TIKTOK_MANUAL_VERIFICATION_ON_POSTS=true
```

When challenge/captcha is detected, the monitor pauses up to the timeout so you can solve it manually, then continues automatically.

### If no posts are detected

1. Set `HEADLESS=false` in `.env` and run one cycle.
2. Check the latest run `error_message` in the dashboard; it now includes diagnostics like `candidates_found`, `seen_skipped`, `open_failed`, and `block_reason`.
3. Ensure scheduler and dashboard are started from the project root so they use the same DB paths.
