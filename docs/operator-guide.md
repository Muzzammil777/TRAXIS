# TRAXIS operator and developer guide

TRAXIS processes local replay and HTTP/MJPEG feeds on a Windows laptop. The Operations wall shows actual camera frames and opens saved sighting evidence. FastAPI saves sightings in hosted Supabase PostgreSQL and keeps evidence JPEGs in private Supabase Storage.

## One-time setup on Windows

Run these commands in PowerShell from the repository root. Use 64-bit Python 3.10 or 3.11 and Node 20.19+ or 22.12+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
python -m venv .venv-models
.\.venv-models\Scripts\python.exe -m pip install 'torch==2.7.1' 'torchvision==0.22.1' --index-url https://download.pytorch.org/whl/cpu
.\.venv-models\Scripts\python.exe -m pip install -r laptop/requirements.txt
npm.cmd --prefix frontend ci
```

Create the server environment file and open it for editing.

```powershell
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
notepad backend/.env
```

- `DATABASE_URL` uses the Supabase **Session pooler** connection string. Replace the password placeholder with your URL-encoded database password. Keep `sslmode=require` or configure certificate verification with `verify-full`. [Supabase connection guide](https://supabase.com/docs/guides/database/connecting-to-postgres)
- Set `SUPABASE_URL` to your HTTPS project URL and `SUPABASE_SECRET_KEY` to a server-side Supabase secret key. The template supplies the bucket name. [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys)
- Create a **private** bucket named `traxis-evidence` in Supabase Storage and set `SUPABASE_STORAGE_BUCKET=traxis-evidence`. Keep anonymous and regular authenticated roles from reading or writing evidence objects through Storage policies. [Supabase bucket access](https://supabase.com/docs/guides/storage/buckets/fundamentals)
- Keep the distinct values already in `TRAXIS_INGEST_TOKEN` and `TRAXIS_VIEW_TOKEN`. If starting with a new environment file, run the command below twice in your own terminal and place each generated value in the corresponding field. The laptop only needs the ingest token. The browser only needs the view token and keeps it in memory until you lock or reload the page.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

For Milestone 2, use separate values for `TRAXIS_ADMIN_TOKEN` (Settings) and `TRAXIS_CASE_TOKEN` (case staff) in `backend/.env`. Generate both with the same command when setting up a new environment. Restart FastAPI after editing the environment. The browser uses `TRAXIS_VIEW_TOKEN` to unlock the workspace and prompts separately on the restricted screens.

### Laptop models

```powershell
New-Item -ItemType Directory -Force data/models | Out-Null
curl.exe --fail --location --output data/models/yolo11n.pt.part https://huggingface.co/Ultralytics/YOLO11/resolve/main/yolo11n.pt
if ($LASTEXITCODE -eq 0) { Move-Item -Force data/models/yolo11n.pt.part data/models/yolo11n.pt }
.\.venv-models\Scripts\python.exe laptop/process_clip.py --check-models
```

- [Ultralytics YOLO11n](https://github.com/ultralytics/yolo11) detects COCO cars, motorcycles, buses and trucks. ByteTrack groups detections by vehicle passage.
- [Open Image Models](https://github.com/ankandrew/open-image-models) supplies the YOLOv9-t plate detector. [Fast Plate OCR](https://github.com/ankandrew/fast-plate-ocr) supplies the CCT-XS v2 global OCR model. FastALPR downloads and caches both ONNX models when they first load. The three models run on CPU.
- TRAXIS saves the full camera frame associated with the selected track reading and keeps its plate crop separately. A plate whose center falls inside another tracked vehicle is skipped for that frame to avoid assigning it to the wrong vehicle. Missing or unusable text is marked **Unreadable**.
- OCR confidence averages the scores for the actual plate characters, excluding separators and unused model slots. A readable result needs at least four characters, a plate crop at least 12 pixels tall, mean confidence of at least 80%, and at least 50% for each scored character. Conflicting high-confidence text within a passage keeps it **Uncertain**. These are review thresholds. Even a high score can be wrong.
- For a potentially readable plate containing O/0, I/1, B/8 or S/5, the worker checks a mildly sharpened copy. If the two reliable results disagree only on these lookalikes, the passage stays **Uncertain**. This check never substitutes characters. Inspect the original crop before confirming a match. Previously stored sightings remain unchanged.
- The clip importer and camera worker close a passage when a sample shows the vehicle has been absent for more than three seconds. A later appearance can count as a separate passage even when the tracker reuses its ID.

### Verify the database, migrate, and start

In the first PowerShell terminal, from the repository root:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m traxis.config
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m uvicorn traxis.api:app --host 127.0.0.1 --port 8000
```

The database command runs `SELECT 1` over TLS without printing credentials. FastAPI also verifies the database connection and bucket privacy at startup.

In a second PowerShell terminal, from the repository root:

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open [TRAXIS Evidence](http://127.0.0.1:5173/) and enter the value of `TRAXIS_VIEW_TOKEN`.

After setup and migration, double-click `start.bat` or run `.\start.bat` from the repository root in PowerShell to start the API, frontend, and camera worker. The worker waits for the API before loading the laptop models.

### Run the two-camera demo

From the repository root, update the laptop environment, apply the additive migration, and start the project. Stop earlier API and Vite instances before launching.

```powershell
.\.venv-models\Scripts\python.exe -m pip install -r laptop/requirements.txt
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\start.bat
```

Wait for **Camera worker ready** in the worker window. If you started the API manually, run the worker from the repository root:

```powershell
.\.venv-models\Scripts\python.exe laptop/camera_worker.py --api http://127.0.0.1:8000
```

For a local API, the worker reads the ingest token from the environment, `laptop/.env`, or the existing `backend/.env`. Use a single worker to control the configured cameras. The worker uses CPU inference with the Milestone 1 models and a separate reader, pending frame slot, and ByteTrack state for each source. The API keeps the latest preview in memory. Use one API process for the camera wall.

1. In the browser, unlock the workspace and open **Settings** with `TRAXIS_ADMIN_TOKEN`. Create a location and register two cameras there. Select **Local video replay**, enter `first.mp4` for both, and keep **Samples per second** at `1`. The two camera IDs identify separate sources for the concurrency test.
2. Click **Test frame** on each camera and check that its actual preview appears. Click **Start** on both cameras and switch to **Operations**. Inspect the two **REPLAY** previews, frame age, processing rate, and recent sightings. At the end of each recording the tile retains its last frame and shows **ENDED**. Open a recent sighting to inspect its saved evidence.
3. Start both cameras again. Stop one while they are running and verify the other keeps advancing. Start the stopped camera to replay from the beginning. When the same camera, recording, start frame and track ID identify a saved passage, TRAXIS keeps the original sighting and evidence. The worker also reconnects to an interrupted live stream independently.
4. Open **Cases** and unlock it with `TRAXIS_CASE_TOKEN`. The **Saved cases** list shows the newest entries first. Select any case to open its details. To test intake, create a fictional case and confirm the owner contact checkbox, then reopen it from the list.

To remove a camera, open **Settings**, click **Delete camera** on its card, and confirm. Its feed stops and the camera leaves Operations. Existing sightings and evidence remain available in **Sightings**.

### Connect a phone camera

1. Connect the phone and Windows laptop to the same Wi-Fi. Start the phone app's HTTP/MJPEG stream and note the stream URL shown in the app. Start the API and laptop camera worker using the commands above.
2. Open **Settings**, unlock administrator access, and choose **Phone camera (IP address)** under **Add camera**. Enter a camera name and select its location.
3. If the app shows `http://192.168.1.42:8080/video`, enter phone IP `192.168.1.42`, port `8080`, and stream path `/video`. Copy the actual port and path from your app. Check the assembled URL shown in the form.
4. Click **Test connection**. A successful test displays a frame decoded by the laptop camera worker. If the address is unreachable, confirm the phone app is streaming and check the Wi-Fi, IP, and port. If the address responds without video, check the **Stream path**. An app's landing page can load without supplying an MJPEG stream.
5. Click **Save camera**. Operations opens with the named **LIVE** tile. For a credential-free URL supplied by the phone app, you can also choose **Full stream URL** and paste the HTTP or HTTPS URL using the phone's local IP.

If the phone app shows `http://192.0.0.4:8080/video`, use that exact address. **Test connection** checks whether the laptop can reach it and decode a frame.

For streams with credentials, set the URL only in `laptop/.env`. A username and password may be included as URL-encoded Basic Authentication credentials. Use a laptop source alias for URLs with access tokens. Restart the laptop worker after editing the file.

```powershell
if (!(Test-Path laptop/.env)) { Copy-Item laptop/.env.example laptop/.env }
notepad laptop/.env
```

For example, set `TRAXIS_CAMERA_PHONE=http://192.168.1.42:8080/video`, replacing the address and path with the app's values. Choose **Laptop source alias**, enter `PHONE`, and test and save it. Click **Start** on the saved tile. Previously saved aliases still use their existing laptop configuration.

A live tile shows **STALE** after the latest frame stops advancing and displays its age. Frame age measures time since laptop receipt, including the time since the last preview update. Mean delay measures time from laptop receipt to inference start. Processing fps is completed inference frames divided by the run duration. Preview updates run separately from inference. Render relays test requests to the laptop worker, which opens the LAN connection and returns the result.

### Process and inspect a clip

Put a permitted video in `data/clips/`. To play it in Operations, start the camera worker, then use **Settings → Add camera → Local video replay** as described above. For a direct command-line import, run the following in PowerShell from the repository root.

```powershell
$traxisIngest = Read-Host 'TRAXIS_INGEST_TOKEN' -AsSecureString
$env:TRAXIS_INGEST_TOKEN = [System.Net.NetworkCredential]::new('', $traxisIngest).Password
.\.venv-models\Scripts\python.exe laptop/process_clip.py first.mp4 --camera 'North Gate'
```

Replace `first.mp4` and `North Gate` with your file and camera label. Use `--stride 1` to inspect every frame of a fast passage. Use the same clip, camera, stride and models to retry an import. The API reuses the sighting ID for the same passage and payload. Clip-relative time refers to the frame saved as evidence. The console lists sightings in time order within each recording and marks the gap between recordings as unknown.

1. Select **Refresh** and choose the sighting ID printed by the importer. Inspect both images when available and verify the **REPLAY** label, camera, clip time, confidence and OCR status.
2. Repeat the import command and confirm that it prints **Already saved** with the same ID.
3. Stop FastAPI with Ctrl+C and run the same Uvicorn command. Refresh the browser and reopen the sighting. Compare the ID, OCR and images.
4. Repeat with a second permitted recording if available.

## Verification commands

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv-models\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q backend laptop
npm.cmd --prefix frontend run build
Push-Location backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Pop-Location
```

## Milestone 3 operator demo

Set a distinct `TRAXIS_REVIEW_TOKEN` and the reviewer's display name in `TRAXIS_REVIEWER_NAME` in `backend/.env`. The API records this configured identity on decisions. To generate a review token, run the first command below and copy its result into the ignored environment file. Apply the migration once, then restart the API and frontend. Start the laptop worker after the API is ready.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\start.bat
```

```powershell
.\.venv-models\Scripts\python.exe laptop/camera_worker.py --api http://127.0.0.1:8000
```

1. In **Cases**, unlock with `TRAXIS_CASE_TOKEN`. Open a fictional case for the plate shown in your permitted test clip. Use a report time before the observation. **Last reported location** preserves what the reporter supplied. The case automatically adds its plate as **Reported missing** and initially shows **No confirmed camera sighting yet**.
2. In **Settings**, register two replay cameras at locations of your choice. Set each camera's **Recording start time** before starting the replay. Supply real recording starts for historical footage or choose controlled times for a demo. To show numbered pins, supply latitude and longitude when adding the locations. Times entered in the browser use its local time zone.
3. Start each replay. Open the matching **Pending review** incidents in **Operations**. Inspect the images and OCR, unlock review with `TRAXIS_REVIEW_TOKEN`, enter a reason, and confirm or dismiss each match. Review order does not change the order of the confirmed observations. Use the **Dismissed** filter for review history.
4. Return to the case and select it from **Saved cases**. Check the **Last verified camera sighting**, elapsed time, and camera pins when available. The timeline shows observations and marks the road between cameras as unknown. A replay without a recording start shows **Recording time unavailable** and has no cross-camera interval.
5. In **Plate search**, search for a plate with different spacing, hyphens, or case. Open a result to inspect its review status and evidence. Use **Watchlist** with the review token to add and retire separately flagged plates. Flagged entries have a reason and a start and end time.

Matching applies to new sightings. Existing cases are enrolled by the migration. Eligibility uses the observation time when available and ingestion time for recordings without a start time. A replay observation snapshots the recording start, clip offset, camera label, location and any coordinates at ingestion.

### Cases basemap

The Cases screen uses [MapLibre GL JS](https://maplibre.org/maplibre-gl-js/docs/) with [OpenFreeMap Liberty](https://openfreemap.org/quick_start/). The public OpenFreeMap instance is free and requires no account or API key. MapLibre displays the basemap's attribution for OpenFreeMap, OpenMapTiles, and OpenStreetMap. [OpenFreeMap service information](https://openfreemap.org/)

Install the updated frontend dependencies with `npm.cmd --prefix frontend ci`. Optionally set these public Vite values in `frontend/.env.local` or on the frontend host, then restart the Vite dev server or rebuild the production frontend.

```dotenv
VITE_CASE_MAP_STYLE_URL=https://tiles.openfreemap.org/styles/liberty
VITE_CASE_MAP_CENTER=78.09,10.955
VITE_CASE_MAP_ZOOM=14
```

The center is in longitude, latitude order. Leave it unset to fit the case's mapped positions automatically. Add camera coordinates in **Settings** before recording sightings. Select a numbered pin or a timeline entry to view its evidence without leaving the case. At shared coordinates, each sighting retains its own numbered button. Sightings without coordinates are marked **Camera location not mapped**.

The browser requests public map assets for the displayed viewport. It draws camera pins locally and retrieves case data and evidence through TRAXIS. The demo requires internet access and WebGL support to display the basemap. The timeline and its evidence remain usable if the map cannot load.

In **Settings**, use **Find location on map** when adding a location. Submit a place or address search, select the matching result, then click the map to place the pin exactly. The form fills in the coordinates for you. The search uses OpenStreetMap Nominatim by default. For a shared deployment with regular traffic, configure a Nominatim-compatible search endpoint through `VITE_LOCATION_SEARCH_URL` when building the frontend. [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)

Run the map browser check from the repository root with Microsoft Edge installed:

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe scripts/check_case_map.py
```

### Isolated Milestone 3 verification

The browser test uses Microsoft Edge, local PostgreSQL at `127.0.0.1:55432` over TLS with the test login `traxis_test`, and temporary JPEG fixtures. Run it from the repository root with a disposable local PostgreSQL instance. It creates and drops its own database, and starts its own API and Vite processes on ports 8002 and 5174.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe scripts/check_milestone3.py
```

Verified with fixtures: the pre-existing report location, automatic watchlist enrollment, exact plate matching, duplicate upload handling, permission checks, reverse-order confirmations, the 4 min 28 sec interval, untimed recordings, dismissal and expiry, plate search, and persistence after restart. A separate regression run used the laptop worker with a local HTTP/MJPEG fixture and `first.mp4` replay. Hosted Case #2, sighting #1, and both evidence JPEGs matched their pre-migration snapshots. A real multi-camera watchlist run with a physical phone remains pending.

- **Passed on this workspace** · The dependency checks, Python compilation, TypeScript/Vite build, model loading on CPU, hosted PostgreSQL TLS connection and migration `0001_sightings`.
- **Passed locally** · A short clip made from the [FastALPR upstream sample](https://github.com/ankandrew/fast-alpr/blob/v0.4.0/assets/test_image.png) produced one sighting across 12 frames with actual OCR. With temporary PostgreSQL and a local Storage test double, retry returned the same ID and the browser retrieved both JPEGs after restarting FastAPI. Separate API checks covered concurrent duplicate uploads and rejected unauthorized evidence access.
- **Passed with hosted Supabase** · The laptop imported `first.mp4`. The browser displayed sighting #1 and both evidence images. The same sighting and byte-identical JPEGs were retrieved after an API restart. Only one clip was available for this check. Camera footage, model weights and environment files are ignored by Git.

### Milestone 2 verification

- Migration `0002_operations` preserved sighting #1 and both evidence images. A location and two replay cameras registered through Settings persisted across an API restart. Fictional case #1 reopened after restart, and the evidence and administrator tokens were denied access to its contact.
- **Two-camera replay concurrency test on the i7-8665U** · Both cameras used `first.mp4` at a configured 1 sample/s. The browser and hosted acceptance session took 89.7 seconds.

| Source | Run duration | Processed frames | Actual processing rate | Mean delay to inference | Dropped samples |
| --- | ---: | ---: | ---: | ---: | ---: |
| Replay Camera A (#1) | 9.42 s | 10 | 1.06 fps | 41 ms | 0 |
| Replay Camera B (#2) | 9.44 s | 10 | 1.06 fps | 44 ms | 0 |

- Camera B kept producing frames and completed a sighting upload while Camera A was stopped. Camera A recovered independently. A local HTTP/MJPEG loopback test with frames from the clip also passed Basic Authentication, stale frame detection, and recovery.
- **Phone registration update** · Browser checks against a local MJPEG test stream covered URL assembly, invalid IP and port, a decoded preview, changed fields clearing the preview, a wrong path, an HTTP 200 landing page, a stream with no readable frames, and an unreachable port. Save persisted a LIVE camera across an API restart. Saved alias and replay cameras still decoded frames. The hosted camera configurations, sighting #1 and its images, and case #1 were checked without adding a test camera to hosted Supabase.
- **Pending hardware check** · Verify a real phone on the same Wi-Fi with the instructions above. Check preview updates, measure delay, interrupt the phone stream, and verify the other camera continues. The replay check reused one file under two camera IDs.

## Milestone 4 owner email and verified recovery

The API uses Resend over HTTPS. Set these values in the ignored `backend/.env` file or in the Render API service's environment. Use a Resend-verified sender and a key that can send and retrieve emails. Resend requires Full access for retrieving the delivery status. Keep this key on the API service. [Resend API key permissions](https://resend.com/changelog/new-api-key-permissions)

```dotenv
TRAXIS_CASE_STAFF_NAME=Demo case operator
TRAXIS_RESEND_API_KEY=
TRAXIS_EMAIL_FROM="TRAXIS <notifications@your-verified-domain.example>"
TRAXIS_CONTROL_ROOM_CONTACT=control-room@your-team.example
TRAXIS_OBSERVATION_TIME_ZONE=Asia/Kolkata
```

Use the existing Supabase **session pooler** connection. The email worker coordinates delivery, address edits, and case closure with a PostgreSQL advisory lock on a database session. The API can run without Resend configuration. Explicitly requested emails remain **Pending** until the provider is configured.

From the repository root, install the updated dependencies, migrate, and restart:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\start.bat
```

For camera input, wait for **Camera worker ready** in the worker window.

### Manual demo with a team-controlled inbox

1. Open a fictional case with a fictional phone contact. Keep the existing contact field and its verification separate from **Owner email**. In the case, save the team inbox address and tick the email verification checkbox only after confirming the team controls that address. Saving a different address clears email verification.
2. Create a matching replay observation with a configured recording start time. In **Operations**, unlock review and enter a reason. Choose **Confirm sighting and notify owner**. For an unverified address, choose **Confirm match** first. After verifying the address, select that confirmed entry on the case timeline and click **Notify owner**.
3. In the case's **Notification history**, check the status and the provider result, then check the team inbox. Confirm the message contains the case ID, observation time with time zone and control-room contact. Use **Refresh email status** if needed. For an explicitly failed attempt, **Retry failed email** creates a fresh attempt on the same notification.
4. After verifying recovery separately, click **Record recovery and close case**. Enter the verification time and explanation. Reopen the case after restart and check that closure, evidence, the map, and notification history are still present.

Each explicit request is stored once per case, sighting and channel. **Submitted** means Resend accepted it. **Delivered** requires an explicit delivery event returned by Resend. After an uncertain result, the worker reconciles with the original payload and idempotency key within 23 hours. After that window the outcome stays unknown and staff should check the provider dashboard. A closed case suppresses unsent work. An already accepted message keeps its delivery history. [Resend idempotency](https://resend.com/docs/dashboard/emails/idempotency-keys) · [Retrieve sent email](https://resend.com/docs/api-reference/emails/retrieve-email)

### Run the isolated Milestone 4 checks

Use the disposable local PostgreSQL instance documented under Milestone 3. If you need to start one on this Windows laptop, use these commands with Node.js and Git for Windows installed. The test server listens on loopback port 55432.

```powershell
$traxisTestRoot = Join-Path $env:TEMP ('traxis-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $traxisTestRoot | Out-Null
npm.cmd install --prefix $traxisTestRoot '@embedded-postgres/windows-x64@19.0.0-beta.20'
$traxisPgBin = Join-Path $traxisTestRoot 'node_modules/@embedded-postgres/windows-x64/native/bin'
$traxisPgData = Join-Path $traxisTestRoot 'db'
& (Join-Path $traxisPgBin 'initdb.exe') -D $traxisPgData -U traxis_test -A trust --no-locale --encoding=UTF8
& 'C:/Program Files/Git/usr/bin/openssl.exe' req -new -x509 -nodes -days 1 -subj /CN=localhost -keyout (Join-Path $traxisPgData 'server.key') -out (Join-Path $traxisPgData 'server.crt')
& (Join-Path $traxisPgBin 'pg_ctl.exe') -D $traxisPgData -l (Join-Path $traxisTestRoot 'postgres.log') -o '-h 127.0.0.1 -p 55432 -c ssl=on' -w start
```

Run from the repository root with Microsoft Edge installed. The script creates a temporary database, disables the live API email worker in the fixture, and exercises the persisted queue with an HTTP mock. It uses fictional addresses and makes no Resend requests.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe scripts/check_milestone4.py
.\.venv\Scripts\python.exe scripts/check_milestone3.py
.\.venv\Scripts\python.exe scripts/check_case_map.py
```

Stop the disposable instance after testing:

```powershell
& (Join-Path $traxisPgBin 'pg_ctl.exe') -D $traxisPgData -m fast -w stop
```

## Milestone 5 release checks

### Phase 1 audit

The 14 rows follow the master feature spec. Its checklist counts, sample dashboard values and OCR target are planning references. [Master feature spec](master-feature-spec.md)

| Phase 1 feature | Status | Evidence and limits |
| --- | --- | --- |
| Four camera feed integration | Verified | Settings and Operations render four persisted nodes. The four-feed MJPEG simulation ran independent readers and recovered from a disconnect. Physical feeds remain unverified. |
| AI vehicle detection | Verified | YOLO on CPU detected vehicle passages in the offline `first.mp4` smoke check. Hosted sighting #1 contains real vehicle evidence. |
| License plate detection | Verified | The laptop plate detector produced sighting #1's private crop, which still opens after migration. |
| OCR and ANPR | Verified | Sighting #1 preserves a real OCR result. The replay pipeline runs offline on `first.mp4`. Held-out accuracy is pending test footage. |
| Detection validation and deduplication | Verified | `POST /api/sightings`, M3 and M5 fixtures cover readable, uncertain and unreadable results and idempotent passage upload. |
| Centralized detection database | Verified | Supabase sighting #1 and both protected images reopen. The tests verify storage and restart persistence. |
| Vehicle activity history | Verified | Sightings and the Cases timeline expose capture-ordered history with evidence. M3 and M5 fixtures confirm elapsed time and latest verified observation. |
| Registration number search | Verified | Plate Search and `GET /api/sightings?plate=…` pass the M3 normalized search and evidence checks. |
| Road-aware trajectory reconstruction | Verified | Settings camera connections and the M5 Cases fixture check a directed connection through an unobserved camera and incomplete coverage. The timeline shows observed positions and actual times. |
| GIS trajectory visualization | Verified | Cases MapLibre pins highlight the selected sighting. `scripts/check_case_map.py` covers coordinates, shared pins, selection and basemap fallback. |
| Vehicle counting and basic traffic analytics | Verified | Traffic and `GET /api/traffic` pass the M5 filter, two passages and one distinct plate, hourly volume, unreadable, empty and downtime checks. |
| Blacklist management | Verified | Watchlist and `/api/watchlist` support independent dated flags with reasons and retirement. Missing-vehicle cases link automatically. M3 and M4 check retired or expired entries and case closure. |
| Real-time blacklist notifications | Verified | The M5 browser fixture receives popups from the live queue and while viewing history, opens evidence and highlights the selected camera. An upload retry produces no duplicate. |
| Centralized web dashboard | Verified | The production build and browser rehearsal exercise Operations, Settings, Traffic and Cases. M3 and M4 cover other operator flows. Render deployment needs project access. |

M4 owner email and verified recovery remain available. The mock provider checks submission, delivery evidence, retries and suppression. Actual team inbox receipt is pending.

### Start the demo

Run from the repository root. Stop existing API, frontend and worker sessions before restarting the changed code.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\start.bat
```

Wait for **Camera worker ready** in the worker window before starting a camera.

Open the dashboard in the browser with `Start-Process 'http://127.0.0.1:5173'`. Use the configured evidence, admin, case and review tokens on the corresponding screens.

### Five-minute panel walkthrough

1. **Minute 1**. Open Operations with two active feeds. Explain LIVE and REPLAY, show frame age and processing rate, and briefly interrupt one live feed if available. In Settings, rename a test location and point out that historical sightings retain their capture labels.
2. **Minutes 2 and 3**. Open a fictional case on the isolated rehearsal database, use a team-controlled inbox and verify that address on the case. Use a team-controlled replay captured after the case report time. In Settings, set each recording start time so the two observations are 4 min 28 sec apart, and create directed connections from North Gate through Middle Gate to East Gate. Start the replays. In Operations, open the pending match, inspect both images and choose **Confirm sighting and notify owner** once. Confirm the second passage without requesting another email. Confirmed review history stays visible. Repeat the same passage upload in the automated rehearsal to demonstrate deduplication.
3. **Minute 4**. Open the case and select the East Gate pin, then the North Gate timeline entry. Show the interval, evidence and the network compatibility label even though Middle Gate has no sighting. For a disconnected part of the graph, show **Connection unknown with current coverage**. The graph uses today's configured links. Lack of a link or detection gives no basis for a suspicion alert.
4. **Minute 5**. Open Traffic and filter to the demo recording time with **Replay only**. The same readable plate at two cameras is two passages and one distinct plate. Open the team inbox and case notification history. Record recovery separately, close the case and verify the history remains.

The browser/API rehearsal uses fictional case data and a mock provider. Real receipt requires a Resend-verified sender and a team-controlled inbox. For a live-email demo use a team-approved demo database with the provider settings above.

### Traffic and camera coverage

Traffic opens on live passages from the last 24 hours. Use **Last hour**, **Last 24 hours**, or a custom range with **Apply filters**. The start is inclusive and the end is exclusive, with a maximum range of 31 days. The form and hourly labels use the browser's time zone. **Replay only** and **Live and replay** use each configured recording start plus clip offset. Untimed recordings remain available in Sightings. A passage is a saved vehicle detection event. Distinct readable plates are deduplicated across cameras by normalized OCR text. Unreadable and uncertain passages have separate counts. Choose a camera bar to inspect its counted sightings.

Camera availability shows the latest status at refresh. Stale, unavailable and missing laptop heartbeats are explicit downtime states. Stopped cameras and completed replays have separate states. Current status and historical passage counts measure different things. Historical feed uptime is unavailable.

### Repeat the Traffic, Cases, and A–D replay checks

Start the disposable PostgreSQL instance from the Milestone 4 instructions above. In PowerShell at the repository root, run each check separately. The scripts create their own locations and cameras, use local evidence storage, and disable provider email. The replay check uses the installed laptop models and leaves the configured cameras in Supabase alone.

```powershell
$traxisScreenshots = 'data/evidence/ui-checks'
.\.venv\Scripts\python.exe scripts/check_traffic_trajectory.py --screenshots $traxisScreenshots
.\.venv\Scripts\python.exe scripts/check_replay_layout.py --screenshots $traxisScreenshots
.\.venv\Scripts\python.exe scripts/check_case_map.py
npm.cmd --prefix frontend run build
```

The first check opens Traffic at 1366×768. Select **Live and replay** and enter 10 February 2026, 10:00:03 through 10:30:00 in India time for the deterministic fixture. It expects four passages, two distinct readable plates, one unreadable, and one passage per camera A–D. From is inclusive. To is exclusive. The hourly chart shows local-time intervals within the selected range and hides empty intervals by default. Selecting a camera bar opens its counted sightings. **Back to Traffic** restores the same filters and camera selection after opening evidence.

The Cases fixture confirms B before A. Select the case for **FIXTUREX** to check A at 10:00:03, B at 10:04:05, an interval of 4 min 2 sec, and B as the latest verified sighting. Pin 2 and row 2 select the same evidence. The fixture also checks an unmapped camera and admits a permitted transition through an intermediate camera without a sighting. The map script exercises overlapping pins separately. The screenshots with `fixture` in the names use synthetic evidence.

The second check expects these recordings under `data/clips/` and plays them through the normal camera worker at 1 sample/s.

| Camera | Clip | Recording start used by the check |
| --- | --- | --- |
| A | `cam-a-clear.mp4` | 9 February 2026, 10:00:00 IST |
| B | `cam-b-same-vehicle.mp4` | 9 February 2026, 10:04:02 IST |
| C | `cam-c-near-match.mp4` | 9 February 2026, 10:08:00 IST |
| D | `cam-d-unreadable.mp4` | 9 February 2026, 10:12:00 IST |

To repeat in the browser, run `.\start.bat` and wait for **Camera worker ready**. In **Settings**, verify A–D point to the listed filenames, save the recording start times for new replay observations, then start each tile and open **Operations**. The isolated script registers fresh camera IDs so previously ingested passages cannot mask the result. Open **Traffic**, select **Replay only**, and filter to 9 February 2026 from 10:00:00 to 10:13:00 IST. Open each camera bar to inspect the actual reads. To check the case timeline manually, confirm B and then A only if their evidence supports the same fictional case. Use the fixture for the exact four-passage and interval assertions.

On the Windows i7-8665U laptop, Edge rendered the actual A–D previews and incident queue at 1366×768. The four-feed OCR run stored one passage each for A, B, and C. A and B were uncertain, C was readable, and D returned a preview with zero stored passages. The observed totals were 3 passages, 1 distinct readable plate, 0 unreadable passages, and 2 uncertain reads. The deterministic fixture verifies the counting and case workflow independently of model accuracy.

### Automated rehearsal and stability

Start the isolated PostgreSQL instance using the Milestone 4 setup above. The tests create disposable databases, keep evidence local and keep real email off.

```powershell
.\.venv\Scripts\python.exe scripts/check_milestone5.py
.\.venv\Scripts\python.exe scripts/check_milestone3.py
.\.venv\Scripts\python.exe scripts/check_milestone4.py
.\.venv\Scripts\python.exe scripts/check_case_map.py
npm.cmd --prefix frontend run build
$traxisBenchmark = Join-Path $env:TEMP 'traxis-m5-benchmark.json'
.\.venv\Scripts\python.exe -u scripts/check_camera_load.py --clip first.mp4 --two-seconds 1800 --four-seconds 60 --output $traxisBenchmark
Get-Content $traxisBenchmark
```

The simulation serves frames from a looping recording over independent local MJPEG connections and labels the four cameras **SIMULATION**. It uses the real CPU scheduler, detector and OCR. The benchmark measures feed status and processing, forces a network interruption, and checks that the other readers advance and the interrupted reader recovers.

For a physical benchmark, start two cameras in Settings, wait for frames, and use their camera IDs in the command below. Keep source types recorded with the output. Repeat with all four IDs if hardware is available. Disconnect one feed outside the uninterrupted stability measurement and verify the other counters advance while it recovers.

```powershell
$traxisCameraA = [int](Read-Host 'First camera ID')
$traxisCameraB = [int](Read-Host 'Second camera ID')
$traxisLiveReport = Join-Path $env:TEMP 'traxis-two-feed-live.json'
.\.venv\Scripts\python.exe scripts/measure_feeds.py --camera-id $traxisCameraA --camera-id $traxisCameraB --seconds 1800 |
    Set-Content -Encoding UTF8 $traxisLiveReport
$traxisCameraC = [int](Read-Host 'Third camera ID')
$traxisCameraD = [int](Read-Host 'Fourth camera ID')
.\.venv\Scripts\python.exe scripts/measure_feeds.py --camera-id $traxisCameraA --camera-id $traxisCameraB --camera-id $traxisCameraC --camera-id $traxisCameraD --seconds 1800 |
    Set-Content -Encoding UTF8 (Join-Path $env:TEMP 'traxis-four-feed-live.json')
```

The achieved rate uses the entire measurement window and the processing-counter increase. Queue delay measures camera frame receipt to inference start. Preview frame age is sampled at the API and includes heartbeat age. Display latency on the projector requires a separate end-to-end observation.

### Verification results

- The isolated browser/API rehearsal completed in 14.9 seconds with fictional sightings, local test evidence, and a mock mail provider. It exercised a missing-case alert, a flagged-only alert while browsing history, map selection, traffic counts, location rename, and restart persistence.
- The Milestone 3, Milestone 4 and MapLibre checks passed. The basemap check loaded real streets and locality labels. The M4 mock exercised provider acceptance, delivery evidence, timeouts and retry. No test email was sent to a real inbox.
- The production build and an alternate API URL build passed. Supabase revision `0006_traffic_camera_links` was applied. Case #2, sighting #1, prior review and notification records, and both private evidence files matched pre-migration snapshots. A read-only FastAPI check also verified the traffic endpoint and access control for both evidence images.
- Both saved MJPEG sources were unreachable in the laptop-side frame check. Physical feeds and the projector rehearsal remain pending. The Render services were not deployed because this workspace lacks project access.

### Camera benchmark on 3 December 2026

Windows laptop with a four-core Intel Core i7-8665U and Intel UHD 620. The models ran on CPU at a target of 1 inference sample/s per camera. All benchmark feeds were labelled **SIMULATION** and served looping frames from `first.mp4` over independent local MJPEG connections.

| Run | Camera | Duration | Processed/s | Queue delay | Preview frame age |
| --- | --- | ---: | ---: | ---: | ---: |
| Two-feed stability | 1 | 30 min | 0.922 | 110.7 ms | 259.7 ms |
| Two-feed stability | 2 | 30 min | 0.921 | 109.0 ms | 257.3 ms |
| Two-feed recovery check | 1 | 45 s | 0.956 | 18.9 ms | 237.8 ms |
| Two-feed recovery check | 2 | 45 s | 0.956 | 379.5 ms | 251.0 ms |
| Four-feed benchmark | 1 | 90 s | 0.822 | 509.3 ms | 262.7 ms |
| Four-feed benchmark | 2 | 90 s | 0.789 | 524.8 ms | 254.0 ms |
| Four-feed benchmark | 3 | 90 s | 0.811 | 533.9 ms | 250.2 ms |
| Four-feed benchmark | 4 | 90 s | 0.800 | 512.2 ms | 252.0 ms |

The 30-minute window completed with zero API polling errors. Each feed had 1,755 running samples and one stale sample, so the run missed its zero-stale criterion. The original harness stopped before the deliberate interruption. The updated harness saves the metrics before checking recovery and records whether the measurement stayed continuous.

The 45-second and 90-second follow-up windows each had zero stale samples and zero API polling errors. After each window, disconnecting Camera 1 left the other feeds advancing both frame and inference counters. Camera 1 resumed processing within 1.51 s of restoring the stream in the two-feed check and 0.75 s in the four-feed check.

### Held-out OCR

Held-out OCR accuracy is **pending test footage**. The functional smoke on the i7-8665U CPU processed `first.mp4` at 1 sample/s and found three passages and three plate crops. The model labelled two reads readable and one unreadable.

```powershell
.\.venv-models\Scripts\python.exe laptop/evaluate_ocr.py --smoke --sample-hz 1
```

Save the actual manifest at `data/clips/heldout-labels.json`. Keep clips and labels in this ignored directory. Use footage held out from setup and tuning. Include multiple lighting conditions and one target vehicle per nonoverlapping label window. Clip-relative windows should cover the entire passage. Use `null` for a plate the human labeler cannot read. The example file is rejected by the evaluator. Copy its shape and replace every placeholder with manually checked labels. [Example manifest](examples/heldout-labels.example.json)

```powershell
$traxisCpu = (Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name).Trim()
$traxisOcrReport = Join-Path $env:TEMP 'traxis-heldout-ocr.json'
.\.venv-models\Scripts\python.exe laptop/evaluate_ocr.py data/clips/heldout-labels.json --hardware $traxisCpu --sample-hz 1 |
    Set-Content -Encoding UTF8 $traxisOcrReport
Get-Content $traxisOcrReport
```

The evaluator uses the same replay reader, detector, OCR and passage grouping as Operations. It matches detections to labels by time overlap. Accuracy is exact full-plate reads divided by all labelled readable passages, including missed detections. The report separates human-labelled unreadable passages, uncertain exact reads, unmatched detections and failure types. `first.mp4` is a development clip and is excluded.

To compare the detector on one camera's lane, add `--region 0.36 0.40 0.64 0.68` to the evaluator command, replacing the example bounds with the left, top, right and bottom of your rectangle as fractions of the frame. Include all target vehicles' bottom centers within those bounds. Repeat with the same labels, rate and rectangle plus `--focus-detection`. Compare `exact_full_plates`, `exact_marked_readable`, `wrong_marked_readable` and `unmatched_detections` in the detailed reports. Use different clips for tuning and final evaluation.

For an optional offline watchlist check, save a private file such as `data/clips/heldout-watchlist.json` containing a JSON list of test plate strings (for example, `["DEMO1234", "DEMO5678"]`). Add `--watchlist data/clips/heldout-watchlist.json` to the evaluator command. The report separates correct candidates, wrong matches disproved by a readable label, candidates with unreadable labels, and candidates outside labelled windows. It also reports the exact plate rate when the model marked the read readable. These figures do not measure live alerts: the local check does not evaluate watchlist activation dates, retirement, alert handling or email. No plate strings are included in the score report. Keep the footage, labels and watchlist out of Git.

### Advanced features

| Feature | Status |
| --- | --- |
| Calibrated vehicle speed estimation | Missing |
| Congestion detection | Missing |
| Anomaly or suspicious-vehicle analysis | Missing |
| Traffic density and heatmaps | Missing |
| Aggregate origin-destination analysis | Missing |

## Render deployment

- **API web service** using root directory `backend`. Build with `pip install -r requirements.txt`. Run `python -m alembic upgrade head` as a paid service pre-deploy command or run the PowerShell migration above from an authorized terminal against the target database before deploying on the free plan. Start with `uvicorn traxis.api:app --host 0.0.0.0 --port $PORT` and set the health check path to `/api/health`. Use one API process for the in-memory laptop preview cache. Configure the server environment variables in Render, plus `TRAXIS_FRONTEND_ORIGIN` set to the static site's exact HTTPS origin without a trailing slash. [Render FastAPI guide](https://render.com/docs/deploy-fastapi) [Render deploy steps](https://render.com/docs/deploys)
- **Frontend static site** using root directory `frontend`. Build with `npm ci && npm run build`, publish `dist`, and set `VITE_API_URL` to the API HTTPS origin at build time. [Render static site guide](https://render.com/docs/static-sites)
- **Laptop** Use the importer or camera worker with `--api https://YOUR-API.onrender.com` and the deployed ingest token. Keep live source URLs in `laptop/.env`.

After deploy, check that the API is ready, then open the static site and verify sighting #1 still loads both private images. In Operations confirm that starting a camera connects the laptop worker and restores previews. Use the fictional-case procedure above for email.

Run the database migration before enabling citizen intake. Share `/report.html` on the deployed frontend for submissions. The page returns a receipt. Staff open **Cases → Citizen reports** to review a submission, verify the contact and open a case, or dismiss the report. Opening a case adds it to the watchlist through the same case workflow. The report's last-seen time is shown separately from its submission time.

```powershell
$traxisRenderApi = (Read-Host 'Render API HTTPS origin').TrimEnd('/')
$traxisRenderSite = Read-Host 'Render frontend HTTPS URL'
Invoke-RestMethod "$traxisRenderApi/api/health"
Start-Process $traxisRenderSite
.\.venv-models\Scripts\python.exe laptop/camera_worker.py --api $traxisRenderApi
```
