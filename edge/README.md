# TRAXIS Edge for Android

Independent foreground camera probe. The laptop worker remains the fallback. No network permission, recording, embedded credentials, installed weights or plate recognition. OfflineQueue is a standalone single-consumer spool for **already encrypted** envelopes. It rejects overflow, preserves FIFO order on restart and removes a record only on acknowledgement. Keep it disconnected until device-keystore protection, retention, storage alerts and camera-scoped authorization exist.

## Build and check

Use Gradle 8.9 with JDK 17 or 21, Android SDK platform 35 and Build Tools 34.0.0. Point ANDROID_HOME at the SDK. From this directory run

```sh
gradle :app:assembleDebug :app:testDebugUnitTest
```

On an authorized Android 8+ rear-camera phone, run the app module in Android Studio or use the following from this directory with USB debugging enabled.

```sh
gradle :app:installDebug
adb shell am start -n org.traxis.edge/.CameraActivity
```

Use a synthetic target in a controlled scene. Verify denial and retry, explicit start, increasing frame count and changing sampled Y luminance, rotation, stop, background and restart. Backgrounding and activity recreation require another start. Check camera release and test a sustained session for dropped frames, battery, memory and heat before any field use. These checks require hardware.

## Integration gates

Source baseline 85d425b. No production requests were made.

* backend/traxis/auth.py and operations.py use bearer ingest authorization. GET /api/agent/cameras returns the fleet with revisions and available calibration. POST /api/agent/heartbeat updates one global worker record (204), with JSON queued_uploads, rejected_uploads, low_disk, queue_error and nullable last_upload_at. Never ship the shared token. Require server-enforced camera identity, restricted configuration, heartbeat isolation and revocation first.
* POST /api/agent/cameras/{camera_id}/preview requires Content-Length up to 560000 bytes. Multipart telemetry is JSON up to 2048 bytes per Telemetry, including revision, run_id, status, sequence, processed, dropped, elapsed_s and rate_hz. Optional image is JPEG up to 550000 bytes. Success returns 204. Refresh configuration on 409, including unknown or stopped cameras. Future previews must be opt-in, rate limited, latest only and never queued. No video transport.
* backend/traxis/api.py accepts POST /api/sightings with multipart metadata JSON up to 4096 bytes, vehicle JPEG and optional plate JPEG (5 MiB and 16 million pixels each). Plate output requires its crop. Passage requires camera, clip_sha256, first_frame, track_id, passage_start_ms, timestamp_ms, frame_count and read_status. Preserve vehicle_category, raw_ocr and vehicle, plate and OCR confidence fields when present. Live requires camera_id and timezone-aware captured_at for the selected evidence frame. The current registered live check expects mjpeg. Use the separate phone route below for the local pilot. Never disguise a phone as a replay or MJPEG camera.
* laptop/camera_worker.py hashes a run ID for live clip_sha256. It atomically publishes a local ZIP containing metadata.json, vehicle.jpg (full scene) and optional plate.jpg. The ZIP is not the HTTP body. Preserve camera ID, digest, first frame, track ID and identical payload across retries. Created returns 201, duplicate 200, changed live payload 409. Quarantine conflicts, retry temporary 503 errors with backoff and never synthesize sightings.

## On-device parity checklist

* laptop/process_clip.py and camera_worker.py use data/models/yolo11n.pt with Ultralytics 8.3.228, COCO 2/3/5/7, confidence 0.10, class-agnostic NMS, ROI offsets restored before ByteTrack and bottom-centre crossing checks. Verify exported ONNX layout, channel order, scale, padding, inverse coordinates and whether NMS is in the graph. Match tracker resets and the 3000 ms passage gap.
* fast-alpr 0.4.0 DefaultDetector constructor selects yolo-v9-t-384-license-plate-end2end with threshold 0.4 (the docstring disagrees). Use a vehicle crop, highest-confidence eligible plate, reject overlap with other vehicles and clip coordinates to the image. DefaultOCR uses cct-xs-v2-global-model with its matching config. Verify BGR conversion to configured grayscale/RGB, resize, alphabet, padding and per-character decoding. Pin the actual laptop versions of open-image-models and fast-plate-ocr, which have only lower bounds in the wheel.
* laptop/plate_read.py strips spaces and hyphens, requires ASCII alphanumerics, excludes separators and trailing padding from confidence and checks length >=4, mean >=0.80, minimum >=0.5 and height >=12 pixels. Conflicting confident reads, including the sharpened veto pass, prevent readable status. Preserve original pixels/text and uncertain or unreadable review states.
* Inspected wheel metadata lists AGPL-3.0 for ultralytics and MIT for fast-alpr. Neither establishes permission to redistribute all weights. No tracked model artifacts. Verify licenses, provenance, hashes, output signatures and reference predictions separately for every export and OCR config before bundling. Compare on synthetic or owner-authorized fixtures only. Keep detection, tracking, OCR and evidence selection on the phone.

## Test boundaries

* LumaTest exercises padded rows, pixel stride, offset, crop, odd dimensions and unsigned conversion. CameraActivity samples at most 1024 Y values per frame, limits status updates to twice a second and closes each frame in finally. Frame timestamps are sensor time, never a UTC capture time.
* OfflineQueueTest checks interrupted writes, overflow, FIFO restart and retry. No production storage or transport is attached.
* PlateReadTest mirrors synthetic confidence cases from scripts/check_ocr_scoring.py. Run `python scripts/check_ocr_scoring.py` from the repository root for the laptop reference. This checks review rules only.
* LocalGraphTest runs a test-only ONNX ReduceMean graph on the host JVM using ONNX Runtime 1.22.0. The Android module uses the corresponding Android runtime. LocalGraph accepts only hash-pinned, fixed-shape, single-input and single-output float graphs up to 32 MiB. Supply the digest and shape contract from reviewed application code. Load once on the worker and close after the last inference. Do not load arbitrary files or accept runtime configuration for asset integrity. A model with different types, dynamic dimensions or multiple outputs requires a verified adapter. No graph is loaded by the launcher.

Checkpoint verification used JDK 17.0.13, Gradle 8.9, platform 35 and Build Tools 34.0.0. The debug APK assembled and all eleven host tests passed. The APK signature and launcher were checked with apksigner and aapt. Phone startup, Android native inference, model parity and thermal stability remain unverified.

## Camera frame adapter

RgbInput connects a borrowed CameraX YUV_420_888 frame to LocalGraph on a single worker. It reads row and pixel strides, uses full-image coordinates for chroma, rotates the crop clockwise into a reusable direct float buffer and runs local inference synchronously. It assumes limited-range BT.601 and normalized NCHW RGB. The exact rotated crop must match the model dimensions. This adapter does not resize, letterbox or decode boxes. Validate the actual camera color range, pinned model layout, resize and padding policy before connecting it to the launcher. A test-only ONNX graph computes channel means from synthetic YUV. Its outputs are not detections.

## Local phone intake pilot

The Android launcher stays offline. This branch tests an opt-in FastAPI contract independently of the app. The normal Alembic release chain and dashboard registration still support replay and MJPEG only. The synthetic test applies `backend/proposals/edge_phone.sql` inside a disposable PostgreSQL cluster. This is a local proposal, outside release migrations. Do not apply it to hosted databases.

* The server returns 404 unless TRAXIS_EDGE_ENABLED is exactly 1. The test sets this state in memory. A phone row has source_type phone, source_ref on-device, no recording start time and mode running or stopped. It does not appear in the laptop worker list.
* One credential per camera. The fixture creates a random 32-byte value encoded as 64 lowercase hex digits with an edge_ prefix. Only the SHA-256 digest of the full bearer value is stored in traxis.edge_credentials. Replacing or removing the digest revokes access. No pairing UI, credential delivery or device storage exists yet.
* GET /api/edge/cameras/{camera_id} accepts the assigned bearer and returns only id, name, mode, revision and sample_hz. Stopped devices can check configuration. No worker jobs, fleet access, global heartbeat or preview uploads are granted.
* POST /api/edge/cameras/{camera_id}/sightings requires the same bearer, a running camera, X-Camera-Revision matching the captured configuration and fixed Content-Length at most 10 MiB plus 65536 bytes. Use multipart metadata, vehicle and optional plate as described above. PhonePassage requires a matching integer camera_id and an offset-aware ISO timestamp with T, such as 2026-12-25T04:30:00Z. The server supplies the registered name and location. Persist the selected frame's UTC capture time and sensor-relative timestamp through retries. Never substitute receipt time. The API cannot verify phone clock accuracy.
* Phone passage keys are separate from laptop keys. Acknowledge 201 or an identical retry at 200. Hold 409s for reconciliation. Never relabel old evidence with a new revision after relocation. Stop on 401 or 403. Retry transient 503 responses with backoff. Credentials and revision are checked before duplicate lookup and again under a lock before insertion. Revocation during object storage can leave private unreferenced files. Add reconciliation before rollout.
* The Operations wall labels phone sources separately and suppresses preview requests. No device health or continuous recording is inferred. Other MJPEG-specific analytics remain unchanged.

## Reproduce local checks

Use Python 3.12 with backend/requirements.txt, Playwright Python, Chromium and PostgreSQL 16 initdb and pg_ctl on PATH. Run as a non-root user. The backend tests create a private Unix socket, local tables and synthetic JPEGs. They replace the object store and readiness probe. They never start the production lifespan. Verify PhoneIntake runs, since missing PostgreSQL binaries skip that class.

```sh
PYTHONPATH=backend python -m unittest discover -s backend/tests -v
(cd frontend && npm ci --ignore-scripts && npm run build)
python scripts/check_edge_wall.py
```

The browser check intercepts every request and uses the built dashboard with synthetic responses. The PostgreSQL test exercises the real HTTP routes separately. Full migration history, hosted roles and storage policies, device pairing, encrypted queue delivery and physical camera behavior remain outside this checkpoint.
