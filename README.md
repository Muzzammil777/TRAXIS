# TRAXIS

TRAXIS is a vehicle-sighting and missing-vehicle case dashboard. A Windows laptop reads camera feeds and recordings, detects vehicles, and runs license plate OCR. FastAPI stores sightings in Supabase PostgreSQL and saves evidence images in a private Supabase Storage bucket.

## Features

- **Operations** · Monitor live HTTP/MJPEG cameras and local replays, inspect evidence, and review watchlist alerts.
- **Cases** · Track confirmed sightings on a MapLibre map and timeline, request verified owner notifications, and record recovery.
- **Search and traffic** · Find sightings by plate and drill into passage counts by camera, date, and source.

## Run on Windows

Use Python 3.10 or 3.11, Node.js 20.19+ or 22.12+, and a Supabase project. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
python -m venv .venv-models
.\.venv-models\Scripts\python.exe -m pip install 'torch==2.7.1' 'torchvision==0.22.1' --index-url https://download.pytorch.org/whl/cpu
.\.venv-models\Scripts\python.exe -m pip install -r laptop/requirements.txt
npm.cmd --prefix frontend ci
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Fill in `backend/.env`, create the private evidence bucket, and install the laptop model weights. The [setup guide](docs/operator-guide.md#one-time-setup-on-windows) has the environment variables and model download command.

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\start.bat
```

Start the camera worker from a second PowerShell window in the repository root.

```powershell
.\.venv-models\Scripts\python.exe laptop/camera_worker.py --api http://127.0.0.1:8000
```

Open the [dashboard](http://127.0.0.1:5173/). To play a recording, put it in `data/clips/`, choose **Settings → Add camera → Local video replay**, save the camera, then start it in Settings. Open **Operations** to watch the replay.

## Verify

```powershell
npm.cmd --prefix frontend run build
Push-Location backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Pop-Location
```

The [Traffic, Cases, and replay checks](docs/operator-guide.md#repeat-the-traffic-cases-and-ad-replay-checks) use disposable PostgreSQL and local fixtures. The guide includes the A–D demo, recorded verification results, and [deployment instructions](docs/operator-guide.md#render-deployment).

### CI and release status

The [release checks](.github/workflows/release-checks.yml) build the frontend,
run backend unit tests, and exercise Traffic, Cases, and the release rehearsal
against disposable loopback PostgreSQL, synthetic sightings, and mock email.
They do not need Supabase, Resend, model weights, or real footage.

A green run covers the software rehearsal, not live-demo sign-off. Verify two
physical feeds and recovery, held-out OCR, real receipt in the team-controlled
inbox, and the presentation laptop separately. Verify Render separately if
publishing a hosted build. See the [Milestone 5 checklist](docs/operator-guide.md#milestone-5-release-checks).

On Windows the browser fixtures use Edge. On Linux or macOS install Playwright
and its Chromium browser before running them. To use a system Chromium instead,
set `TRAXIS_TEST_CHROMIUM` to its executable path. For the isolated PostgreSQL
service only, set `TRAXIS_TEST_PG_PORT` (default `55432`),
`TRAXIS_TEST_PG_PASSWORD` if required. The scripts require PostgreSQL TLS
and connect only to `127.0.0.1`. Do not run them against a local instance
that carries real data.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI, database migrations, and backend tests |
| `frontend/` | React dashboard |
| `laptop/` | Camera worker, clip importer, and OCR evaluation |
| `scripts/` | Integration checks and benchmarks |
| `docs/` | Operator guide, project plan, and design references |
