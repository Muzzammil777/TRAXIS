# TRAXIS

TRAXIS is a vehicle-sighting and missing-vehicle case dashboard. A Windows laptop reads camera feeds and recordings, detects vehicles, and runs license plate OCR. FastAPI stores sightings in Supabase PostgreSQL and saves evidence images in a private Supabase Storage bucket.

The [TRAXIS Edge Android probe and local phone intake checks](edge/README.md) are isolated from the laptop workflow. Phone intake is disabled by default.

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

The launcher opens windows for the API, dashboard, and camera worker. Wait for **Camera worker ready** before starting a camera. To start only the worker when the API is already running, use this command from the repository root.

```powershell
.\.venv-models\Scripts\python.exe laptop/camera_worker.py --api http://127.0.0.1:8000
```

For the deployed TRAXIS demo, double-click `start-render.bat` on the Windows laptop. Paste `TRAXIS_INGEST_TOKEN` from the Render API service into the masked prompt. The launcher checks access and starts the worker. Keep its window open once you see **Camera worker ready**, then start the camera in the deployed dashboard's **Settings**.

Open the [dashboard](http://127.0.0.1:5173/). To play a recording, put it in `data/clips/`, choose **Settings → Add camera → Local video replay**, save the camera, then start it in Settings. Open **Operations** to watch the replay.

In **Operations**, filter the camera wall by location or source. Use **Focus** on any tile to enlarge its feed and show its recent sightings, then **Back to grid** to return to the wall. The incident queue stays available in both views.

To rename a registered camera or assign it to another location, unlock **Settings** and choose **Edit camera** on its card. Use **Add location** first if the location is missing. Saved sightings keep their recorded camera and location.

Use **Settings → Find location on map** to search for a place, choose a result, and click the map to position the pin. Save the location, then assign cameras to it.

Use **Report a missing vehicle** on the lock screen or open `/report.html` on the frontend. Reports go to **Cases → Citizen reports**, where case staff verify the contact before opening a case. Run the database upgrade above before starting this version.

The browser remembers unlocked roles while you switch pages. Operations and Watchlist share review access. Use **Lock workspace** to clear every token, or lock an individual role from its page.

## Verify

```powershell
npm.cmd --prefix frontend run build
Push-Location backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Pop-Location
```

The [Traffic, Cases, and replay checks](docs/operator-guide.md#repeat-the-traffic-cases-and-ad-replay-checks) use disposable PostgreSQL and local fixtures. The guide includes the A–D demo, recorded verification results, and [deployment instructions](docs/operator-guide.md#render-deployment).

With the same fixtures and Playwright set up, run `.\.venv\Scripts\python.exe scripts/check_citizen_locations.py` to check submission, staff review, and camera assignment to a pinned location.

To check camera polling recovery and the alert-to-case handoff without live cameras or a database, install Python Playwright and its Chromium browser. After building, run `npm.cmd --prefix frontend run preview` in one terminal and `python scripts/check_operations_recovery.py` in another. The test intercepts API calls and uses only synthetic records. Install FFmpeg with VP8 encoding to include the local replay playback check. Run `python scripts/check_ocr_scoring.py` for the model-free OCR scoring check.

For the frontend motion and feedback check, use Node and Python Playwright with Chromium. From the repository root, run `npm --prefix frontend ci`, `npm --prefix frontend run build`, then `npm --prefix frontend run preview -- --host 127.0.0.1 --port 4189 --strictPort`. Leave `VITE_API_URL` unset for this build. In a second terminal run `python frontend/check_motion.py`. The test intercepts API requests and exercises the dashboard and citizen form with synthetic records on desktop and a reduced-motion mobile viewport. Set `TRAXIS_SCREENSHOTS` to an existing output directory to save previews. No laptop worker, database, or email service is required.

In Operations or Cases, replay evidence can play a short excerpt from the original local recording. Choose the unchanged file (128 MiB or smaller): TRAXIS checks its fingerprint in the browser, seeks to the sighting, and plays a window up to four seconds before and after it. No media is uploaded. Live streams do not have stored video in this workflow.

Case staff can download a redacted text summary from an open case view. It lists confirmed observations and UTC times without plate data, camera locations, images, or owner details. Review the timestamps before sharing.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI, database migrations, and backend tests |
| `frontend/` | React dashboard |
| `laptop/` | Camera worker, clip importer, and OCR evaluation |
| `scripts/` | Integration checks and benchmarks |
| `docs/` | Operator guide, project plan, and design references |

## Release checks

Use the disposable TLS PostgreSQL fixture on port 55432 from the operator guide. With Python 3.11, backend requirements, Playwright and Chromium installed, run from the repository root:

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python scripts/check_release.py
```

For system Chromium set `TRAXIS_TEST_CHROMIUM` to its executable. Use a clean checkout with no hosted credentials. The suite uses temporary databases, local images, simulated staff tokens and a mock email transport. See [release and recovery](docs/release.md) for deployment and hardware checks.

### Evidence review and offline comparison

In Sightings, open Plate corrections with reviewer access. Amendments require a reason and preserve the raw reading, watchlist matches, traffic totals and case history. A concurrent change requires reloading the history. Access to these annotations is reviewer-only.

Run `python scripts/check_ocr_scoring.py` without the models. With the model environment active, `python laptop/evaluate_ocr.py data/clips/heldout-labels.json --hardware "CPU model" --watchlist data/clips/private-watchlist.json` compares two rankings on identical detections. Keep private manifests and reports out of source control. The experimental ranking prefers repeated actual readings, then image quality. It never substitutes similar characters. Compare exact full plates, lighting groups, missed passages, false candidates and manually inspect crops. Area, vehicle-to-image ratio, unclipped pixel fraction and sharpness are diagnostics only. Do not promote an experimental ranking without independently reviewed held-out results that improve exact reads without increasing false matches or reducing evidence usability. Synthetic runs validate the pipeline only.

### Historical investigation and Settings demo

In **Cases**, choose the start and end of the historical search when opening a case or approving a citizen report. The initial search uses the case plate. In an open case, expand **Historical investigation** to choose a new window or enter a partial plate such as `DEMO482?`. A question mark matches one character. Use the **Compare sighting** buttons to open up to two evidence records with shared zoom. Reviewers can confirm or dismiss the candidate with a reason. A separate untimed view shows matches without known capture times.

An administrator can turn on **Demo Mode** under **Settings → Presentation**. The bundled fictional clips and map need only the dashboard after the session is unlocked. Follow the three decisions for the search window, evidence review, and recovery. The final screen stays open for replay or exit. The appearance ranking and coverage outage shown in this scenario are scripted demonstrations.

With the disposable PostgreSQL and Playwright setup above, run `python scripts/check_investigation_demo.py` to exercise historical matching and the Settings walkthrough on desktop and reduced-motion mobile. Set `TRAXIS_SCREENSHOTS` to save screenshots. Run `python scripts/make_demo_media.py` with Pillow, FFmpeg, and DejaVu Sans only if the bundled fictional clips need regeneration.

### Experimental vehicle photo search

Enable `TRAXIS_PHOTO_SEARCH=1` on a test API after migration `0011_appearance_search`. A named staff account with case access can open **Plate search → By photo**, select and crop an authorized photograph, and filter the gallery to seven days and 200 sightings. Use **Compare** on a result to view evidence or queue it for review against an open case. Review decisions continue in Operations.

On the Windows laptop with the existing model environment and vehicle detector weights, install `onnx==1.17.0` into the model environment for the one-time export. Run the photo worker separately so it can be stopped without affecting capture.

```powershell
.\.venv-models\Scripts\python.exe laptop/export_appearance_model.py data/models/mobilenet-v3-small.onnx
Start-Process -FilePath cmd.exe -ArgumentList '/c start "TRAXIS appearance worker" /belownormal .\.venv-models\Scripts\python.exe laptop\appearance_worker.py --model data\models\mobilenet-v3-small.onnx'
```

The worker reads `TRAXIS_INGEST_TOKEN` from the process or `laptop/.env`. Pass the test API URL with `--api` when running against a separate backend. It limits CPU inference to one thread and skips archived frames with ambiguous vehicle crops. Similarity expresses distance in the model's feature space. Staff still decide which sightings match the case.

Search photos are cropped and stripped of metadata before private storage. Photo and query features expire after 24 hours. Camera embeddings are tied to the sighting and follow its retention and holds. Provision pgvector before applying the migration to also store typed vectors. The bounded search uses exact normalized vector scoring on installations without that extension.

`python scripts/check_appearance.py` runs the isolated browser and API check with deterministic embeddings. Set `TRAXIS_FIXTURE_ONNX` to the exported model and `TRAXIS_MODEL_PYTHON` to the laptop-model interpreter to run the same fixture with real CPU inference. Synthetic matches establish integration correctness. Operational thresholds require authorized, labelled camera footage.

### Camera calibration and coverage estimates

Apply `0012_camera_intelligence` and set `TRAXIS_CAMERA_INTELLIGENCE=1` to collect live camera health every ten seconds for 31 days. In **Settings → Configured cameras → Calibrate camera**, start or test a feed to draw a normalized detection region and directional crossing line. The numbered point controls also accept keyboard input. Enter a configured coverage polygon as one longitude, latitude pair per line. Mark it verified only after an on-site check. Moving a camera to a different location clears its active calibration and preserves previous observations and historical calibration versions.

For distant traffic, outline a lane with room for the whole vehicle, select **Focus detection on this region**, then save the calibration. The updated laptop worker gives that part of the frame more detector resolution, up to 2×. It still saves the full scene and the original plate crop. Focus starts off. Wide regions may already use the entire frame. Compare missed vehicles and plate mistakes on the same replay before enabling focus on a physical camera.

With the laptop models installed, run `.\.venv-models\Scripts\python.exe scripts/check_detection.py` for a CPU comparison with focus off and on. It draws 48 fictional passages in memory and checks the original evidence and capture time. Repeat with `--alternate` for a second set of 48 with different labels, font, lane position and vehicle sizes. Supply `--font PATH_TO_TTF` if DejaVu Sans Bold or DejaVu Sans Mono Bold is unavailable. Results depend on the font and model versions. This exercise does not measure accuracy on real cameras. See the [operator guide](docs/operator-guide.md) for held-out replay evaluation.

Open **Camera intelligence** to inspect the last hour of health samples and evaluate coverage within a monitoring polygon. The north-up grid uses cell centers to estimate gaps and overlap. A historical date uses the calibration and the most recent nearby availability sample at that time. Missing samples are marked unknown. Sharpness, brightness, unchanged frames, reconnects, and crossings are diagnostics. Crossing counts apply to the current worker run.

Run `python scripts/check_camera_intelligence.py` for the local calibration and coverage fixture. With the configured laptop models, run `python scripts/check_camera_load.py --calibrated --clip YOUR_SIMULATED_CLIP.mp4 --two-seconds 60 --four-seconds 60 --output camera-rehearsal.json` to benchmark calibrated synthetic feeds. Validate real placement, flow directions, and throughput independently.

### Case work and shift handover

Reviewers can assign a pending incident in Operations to a named staff member with review access. Set `TRAXIS_REVIEW_SLA_MINUTES` to change the 30-minute review escalation indicator. Case staff can open **Shift handover** in Cases to see open cases, pending reviews and the latest briefing notes. A case diary records decisions, recovery, case notes and evidence bookmarks. Play the confirmed timeline or use the up and down arrow keys within it. The camera wall has a fullscreen mode.

Use **Print redacted summary** and the browser's PDF destination to save a report containing case status and confirmed timestamps. This print view excludes all photographs and private case details. Use authenticated evidence inspection to review originals.

With disposable PostgreSQL and Chromium, run `python scripts/check_casework.py` to check assignment, case-scoped bookmarks, the diary and handover.

### Citizen tracking and Traffic insights

On a **test API** with the migration head applied, set `TRAXIS_CITIZEN_CODE_SECRET` to a generated secret of at least 32 characters. With the existing test email provider configured, reporters can request a one-time code with their report reference and matching email. Staff can issue a code after verifying a phone-only reporter. The browser holds report access for the current session. Tracking exposes a limited status and supports updates, withdrawal and recovery requests, and private image attachments. Scanned supporting documents must be image files. Staff review these updates in the report or linked case. They do not change the official case outcome automatically.

The citizen page supports English and Tamil, an optional last-seen pin, and an installable public shell. The service worker caches the page and public assets. Verification, report data and attachments require a connection and stay outside the cache.

In Traffic, open **Traffic patterns and coverage** to see vehicle categories, recorded location volumes, availability, comparable directional counts, and aggregate paired travel intervals. Older sightings without a detector class stay in **unknown**. Camera history requires `TRAXIS_CAMERA_INTELLIGENCE=1`. Trips are estimated from consecutive readable plate observations on configured directed links. Small groups are suppressed.

Use `python scripts/check_citizen_portal.py` and `python scripts/check_traffic_insights.py` with disposable PostgreSQL and Chromium. The release suite also tests the built citizen shell and verifies that a stale schema blocks intake before storing evidence. The citizen fixture uses mock email, fictional reports and generated JPEGs.

### Confirmed evidence export

In **Cases → Redact confirmed evidence**, choose a confirmed image tied to the case. Draw opaque masks or position them by percent. After reviewing the preview, download the flattened PNG and its SHA-256 manifest, or print the summary with the redacted image and an optional schematic of the confirmed observations. The checksum manifest supports byte comparison and is unsigned. The app keeps the source in private evidence storage. Print and export use only the prepared image and the limited case summary.

Run `python scripts/check_evidence_redaction.py` with disposable PostgreSQL and Chromium.

### Traffic estimates and parking

Traffic patterns can plot passage volume at recorded camera positions and flag a longer observed median on an eligible link compared with the same window a week earlier. The next-hour live-volume baseline requires three comparable weeks with sufficient coverage and shows their observed range. Parking estimates require an administrator to attest a known occupancy and select calibrated directional gates. The estimate becomes unavailable when a gate stops reporting, its counters reset, or the baseline expires.

Run `python scripts/check_traffic_insights.py` and `python scripts/check_traffic_estimates.py` with the disposable PostgreSQL and Chromium fixture setup.

### Performance evaluation

Import aggregate JSON in **Settings → Performance evaluations**. The workspace distinguishes synthetic fixtures, held-out replay and physical cameras. It stores counts and timing metrics. Keep private sample labels and files off the API and out of Git.

- Appearance: `python laptop/evaluate_appearance.py PRIVATE_MANIFEST.json --model data/models/mobilenet-v3-small.onnx --source held-out-replay --threshold 0.8 > appearance-aggregate.json`. The manifest contains `gallery` and `queries` arrays of objects with a relative `file` and a `vehicle` identity. Use different actual crops for each entry and include query vehicles absent from the gallery. Preselect the threshold using separate development identities. The evaluator ranks candidates on CPU using the worker's embedding. The example threshold is for evaluation only.
- OCR: use the existing held-out evaluator with `--aggregate ocr-aggregate.json` to export counts without labelled samples.
- Camera load: run `python scripts/summarize_feed_evaluation.py MEASUREMENT.json --source synthetic --window 1 > feed-aggregate.json` to summarize a local fixture measurement. It also accepts a single measurement object. Choose the source corresponding to the actual measurement.

Run `python scripts/check_evaluation.py` with disposable PostgreSQL and Chromium.

### Investigation read checks

An exact saved historical search offers **Check lookalike plate reads**. It lists reads differing by one common OCR ambiguity inside the original time, location and camera filters. Inspect the plate crop before deciding whether to search that reading separately. These suggestions do not join the review queue.

Cases flag a pair of confirmed, readable live observations with the same OCR plate, recorded within two seconds at cameras at least 500 metres apart. Check camera time, placement, and the saved images when this appears. This check excludes previously corrected reads and changes no case or review decisions. Run `python scripts/check_matching_advisories.py` with the local fixture setup.
