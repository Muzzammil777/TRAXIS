# TRAXIS Edge for Android

Independent foreground camera probe. The laptop worker remains the fallback. No network permission, recording or embedded credentials. OfflineQueue is a standalone single-consumer spool for **already encrypted** envelopes. It rejects overflow, preserves FIFO order on restart and removes a record only on acknowledgement. The camera has no path into the queue. Only the explicit offline settings exercise uses it.

## v0.6 offline pairing settings

Install the same-certificate pilot update over v0.5. Leave the camera stopped. The non-exported settings screen uses an in-process simulation with a fixed camera 1 scope at pairing.invalid. No DNS lookup, network permission, credential entry, QR input or real enrollment. Each pairing generates 32 random bytes. The simulator keeps a SHA-256 digest in private preferences. DeviceVault seals the credential and queue under the camera-specific Android Keystore key. This simulation shares the app process and cannot demonstrate authentication against a separate server.

1. Open **Offline pairing settings • test only**. Choose **Pair test camera**, then **Check connection**. Expect simulated running revision 0.
2. Tap **Queue TEST42**. Expect one encrypted item. Only the two bundled fictional images are accepted by the UI. A second item is blocked until the first is acknowledged.
3. Tap **Simulate failed delivery**. Expect manual retry and one item. Force-stop and reopen the app and settings. Expect saved credentials awaiting a fresh check and one item.
4. Tap **Simulate revocation**. Expect the credential removed, the queued item retained and delivery disabled. Pair again, tap **Deliver locally** and expect a simulated acknowledgment and zero items. Tap **Unpair**. No automatic retries or actual uploads occur.

PairingSettings refreshes camera ID, mode and revision before queueing or attempting delivery. A stopped camera, wrong camera or changed queued revision blocks POST. Auth rejection forgets the credential. Local unpair keeps encrypted items. The simulation only models configuration, outage, revocation and acknowledgment. The host checks below exercise HTTPS and the API separately. Keep real enrollment and uploads disabled pending owner validation of v0.5 detection, approved credentials and production authorization.

## Synthetic queue and delivery check • tests only

No production pairing or upload is enabled. From the repository root, use JDK 17, the existing Android SDK and Gradle setup, backend test packages, and local PostgreSQL binaries (initdb and pg_ctl on PATH, non-root).

```sh
(cd edge && gradle --offline :app:testDebugUnitTest)
PYTHONPATH=backend:backend/tests python3 edge/tools/check_synthetic_delivery.py
```

1. SyntheticDeliveryTest feeds three fictional observations to PassageTracker. A conflicting read yields no selection. For consistent TEST42 reads it checks the selected frame index, capture time and boxes before using the two fixed JPEG resources for frame 6. These are a generated 160×100 rectangle scene and its 60×18 text crop. Never substitute live data.
2. The host test uses the settings controller and actual EdgeDelivery, DeviceVault and OfflineQueue with a temporary directory, disposable AES key and loopback HTTPS mock. It reconstructs the client with the same key across retries, checks byte stability through 503, 409 and inconsistent acknowledgments, removes the record on a valid duplicate acknowledgment, and checks revocation, the 128-record limit and authenticated corruption rejection. HOLD and RETRY attempts are advanced manually in the test.
3. The Python check replays the JVM report's exact synthetic multipart body with a fresh local credential. Only the fictional body is exported, without HTTP authorization headers. The existing test harness starts a fresh Unix-socket PostgreSQL instance and creates its isolated test schema. FastAPI TestClient exercises actual phone authorization, multipart parsing and idempotent insertion. Private storage and downstream review/matching are mocks. Verify wrong camera 403, stale revision 409, create 201, duplicate 200, changed metadata 409, one row and exactly two matching JPEGs. The test stops the temporary server.

This is a two-stage host check. The mock supplies the Android acknowledgments. The backend replay independently verifies their contract. Android Keystore persistence, handset process death, real network delivery and live evidence handling remain untested.

## Offline passage selection • source-only experiment

The v0.5 live inference path and permissions are unchanged. PassageTracker is a serial, in-memory selector tested with fictional inputs. It has no camera, image buffer, storage, credential, queue or network access. It is a conservative overlap tracker, not a ByteTrack port. Field accuracy, camera lifecycle integration, clock synchronization, JPEG capture and actual delivery of selected passages are unverified.

* Use a separate instance per camera run with fixed upright dimensions and orientation. Supply strictly increasing frame index, elapsed milliseconds and UTC capture instant. Feed empty observations when there is no detection. Invalid geometry or out-of-order frames fail before mutation. Close on stop, camera change, clock reset or rotation to discard unfinished state. Timeouts advance only on incoming observations.
* Accept at most 100 boxes per observation and retain at most 16 tracks. Match same-class boxes with IoU above 0.35. Competing matches or class changes retire the affected tracks. Only the first vehicle can supply a plate, consistent with NanoDet. Require a unique fully contained plate above 0.50, at least 32×12 upright pixels, and two distinct observations agreeing on 4–24 uppercase letters or digits with OCR score at least 0.80. Conflicting qualifying text retires the track. These are experimental selection criteria.
* A gap of 2 seconds expires a track. At 8 seconds of sustained observation, decide once and suppress the remaining continuous dwell. Rank eligible frames by the lowest of the three scores, then larger plate area, then earlier frame. Emit only an **uncertain** review candidate. Suppress identical text for 30 seconds per run. At 64 unexpired keys, drop new selections instead of evicting a protected key. This can suppress legitimate quick returns. Fragmentation, occlusion and differing OCR strings can still produce duplicates.
* Selection contains frame references, upright boxes, the read and fixed JSON metadata. A run digest, first frame and track ID identify the passage. Both timestamp fields and all confidence values belong to the selected frame. There are no images to enqueue. Any future authorized transport must bind the full scene and plate JPEG from that same frame, reuse the exact payload on retries and handle backpressure separately.

From the repository root, with the Android build prerequisites and Python backend test dependencies installed, run

```sh
(cd edge && gradle --offline :app:testDebugUnitTest)
PYTHONPATH=backend python3 edge/tools/check_passage_contract.py
```

The second command consumes only the synthetic TEST42 selection from the JVM test report. It creates two fictional JPEGs in memory, exercises the phone multipart parser via FastAPI TestClient and checks missing crop, cross-camera metadata and missing UTC offset rejections. Authorization, readiness and saving are mocked. No application lifespan or live database is used. The existing delivery retry tests use a separate loopback HTTPS mock.

## Full-frame vehicle test • v0.5

This version supersedes the centre-crop and tight-only descriptions in the earlier checkpoints below. Only the brightness diagnostic still samples a fixed centre patch.

1. Install the signed debug update over v0.4. In airplane mode select **Detect vehicles locally** only. Tap **Test NanoDet offline**. Expect the original synthetic truck and **Full frame passed** for a generated off-centre truck at about 52%. No camera access is needed.
2. Tap **Start camera**. First check a blank scene. Use a consented stationary vehicle displaying a fictional plate. Keep the whole vehicle visible in daylight. Try a central view and reframe toward the edge. Record the upright dimensions, class, peak score and milliseconds, without capturing identifiable footage. A raw 640×480 frame rotated 90° should say upright 480×640. A peak is diagnostic only. The winning class must be a vehicle and exceed 35% for a detection.
3. Stop, rotate the phone and restart. Reselect the mode if Android recreated the activity. The camera metadata corrects sensor orientation. It cannot straighten a sideways photograph inside the scene. Try the vehicle directly before testing screen reproductions.
4. Only after confirming vehicle detection, enable **Find plate**. Check tight or wide candidate coordinates and timing. Then enable **Best-effort OCR**. Test an empty view again. Stop or background to release the camera. Verify the text manually. The detector targets Chinese frontal plates. Indian plates and rear views remain unverified. Never use the OCR score as evidence of identity.

### Frame contract and checks

* CameraX preview fits within the display. Both use cases share a target rotation. Analysis uses the entire supplied crop rectangle with clockwise image metadata, plane strides and limited-range BT.601 conversion. For 640×480 at 90°, fit the upright 480×640 image to 312×416, pad 52 black pixels on each side, then apply NanoDet RGB normalization. The previous 416-square sample kept 56.3% of the frame area.
* Half-pixel bilinear sampling uses eight fractional bits. Clipping removes padded regions. Invert the actual horizontal and vertical resize factors separately before suppression. All on-screen xyxy values are upright analysis pixels relative to the crop origin, independent of preview scaling. The displayed peak on misses includes vehicle channels even when a different class wins.
* Read the original rotated source for plate inference and OCR. Try the strongest vehicle first. If the tight detector misses and exactly one eligible vehicle is present, run at most one additional SSD pass on the upright frame. Require score above 0.50, full containment in the selected vehicle and no overlap with another retained vehicle. OCR still requires at least 32×8 original pixels. The extra pass can increase latency. No association across frames.
* Run `python edge/tools/full_frame_reference.py` from the repository root with NumPy and ONNX Runtime 1.22.0. The generated off-centre case gives 0.1058 on the old crop and 0.5234 on the full frame, xyxy [94.66,26.83,382.01,266.14], and a tight plate score of 0.6681. A different case scores 0.1243 on the tight plate input and 0.6752 with wider context. A third stays below the vehicle threshold at 0.3280. These are selected synthetic checks. They do not establish accuracy on the handset, a sustained frame rate or successful end-to-end OCR.
* The original 48-scene diagnostic below describes square inputs and the v0.4 comparison. The 416-square reference fixtures remain regression tests with explicit crop bounds.

## Optional English OCR • v0.4

1. Install the debug update over v0.3 on the authorized phone. Use airplane mode, select **Best-effort OCR** and tap **Test models + OCR**. Vehicle and plate options enable automatically. No camera access or file selection is needed.
2. Expect two distinct tests. The generated front view checks vehicle and plate localization. The second test reads **TEST42** from a separate generated text crop, with a score around 96% on the host. The first fixture's roughly 23×7 candidate is too small for OCR. Passing these checks does not establish end-to-end recognition.
3. To test live, use only an authorized stationary target with a fictional single-line plate. Tap **Start camera** and keep the entire vehicle centred. Check the vehicle, plate coordinates, OCR text and score separately. Try a blank scene, stop, restart, rotate and background. No frames or reads are saved or sent. The live timing includes all active stages. Deselect OCR to run the older modes.
4. The score is the mean of greedy character scores, not an accuracy estimate. Verify every character manually. The general English recognizer has no verified Indian plate training. The Intel detector targets front-facing Chinese plates. In a Python trial of 48 synthetic vehicle scenes carrying TEST42, 31 passed the vehicle threshold and zero passed the plate threshold. No text crop reached OCR in that trial. This diagnostic varies scale and colour on one generated design. It gives no field accuracy estimate. Evaluate localization and crop resolution on authorized dummy targets before relying on live results.

### Why the 48-scene check stopped before OCR

Run `python edge/tools/ocr_gate_check.py` from the repository root. The diagnostic compares the current tight vehicle input with the whole upright 416×416 analysis square for the **same** 31 vehicle-positive scenes. Both use the pinned Intel weights, 300×300 nearest-centre BGR resize and strict score > 0.50. The comparison does not change the APK or invoke OCR.

| SSD input | Median peak score | Maximum | Score pass with target IoU ≥ 0.50 | Inside vehicle and OCR-size eligible |
| --- | ---: | ---: | ---: | ---: |
| Tight vehicle | 0.000529 | 0.023589 | 0/31 | 0/31 |
| Whole analysis square | 0.084293 | 0.992531 | 10/31 | 10/31 |

All 31 rounded vehicle boxes contained the complete generated target. None failed the minimum vehicle size. The tight resize presented target widths of 33.68–51.28 pixels to SSD. Rejection occurred at the plate score check, before mapping back or applying the 32×8 OCR gate. The comparison changes scale, aspect ratio and context together, so it cannot isolate one cause. The 416 square is already sampled directly from the camera at native pixel spacing. Enlarging those same pixels cannot recover detail.

Next compare both regions on held-out authorized dummy vehicles, blank vehicles and adjacent vehicles. Keep thresholds fixed, require a plate to belong to exactly one vehicle, map to original upright pixels, and verify 0/90/180/270° rotation. Measure target IoU ≥ 0.50, false positives, incorrect associations, exact fictional text matches and phone latency. Require improved localization without new false positives or cross-vehicle reads before changing live behavior. Compare any separately licensed alternative detector on the same inputs. These repeated synthetic patterns do not measure field accuracy.

### English model contract

* [OpenCV Zoo English CRNN](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/text_recognition_crnn) licenses all files in the directory under Apache 2.0. The README links the English VGG BiLSTM CTC source and training reference. See OCR-LICENSE.txt and OCR-NOTICE.txt in assets. This is the October 2022 quantized English variant, unchanged. The [public copy](https://github.com/OpenCVChina/OpenCVBookSourceCode/blob/760bdb1208765c7bc3cd1ef028664b47a3562732/08-文本识别应用/text_recognition_CRNN_EN_2022oct_int8.onnx) matched the official LFS pointer for text_recognition_CRNN_EN_2022oct_int8.onnx before parsing. The app checks crnn-en.bin for exactly 16,378,030 bytes and SHA-256 94117b4c2652337b3f1aef81b2ec15a74e97973b1c58f743e86380b95b95ffa2.
* ONNX opset 11 with com.microsoft QGemm, QLinearConv and LSTM. Host ORT 1.22.0 CPU passed. Android operator support and sustained device memory, heat and latency still need testing. Input float input [1,1,32,100]. Use the top Intel candidate only, round outwards, clip in the upright 416 square and require at least 32×8 pixels and width at least height. Recover RGB, convert to gray using 0.299 R + 0.587 G + 0.114 B, bilinear resize to 100×32 with half-pixel centres, divide by 127.5 and subtract 1. This axis-aligned crop lacks the perspective correction of the Zoo demo.
* Float output [24,1,37] named output. Greedy CTC uses blank 0, then the exact CHARSET_EN_36 order from crnn.py, 0123456789abcdefghijklmnopqrstuvwxyz. Collapse adjacent repeated indices before removing blanks. Uppercase for display. Average stable softmax probabilities on emitted timesteps. Empty decoding produces no read. No automatic review, tracking or evidence creation.
* Run python edge/tools/ocr_reference.py and python edge/tools/ocr_gate_check.py from the repository root with NumPy and onnxruntime 1.22.0. The grayscale crop was generated with ImageMagick using `convert -size 200x64 xc:white -font DejaVu-Sans-Bold -pointsize 44 -gravity center -fill black -annotate +0+0 TEST42 -depth 8 gray:test42-gray.bin`. Use the supplied pixel bytes for exact comparisons. Python returned test42 at 0.96164674 and Kotlin returned TEST42 at 0.96164678 from a nonzero offset in a 416×416 RGB tensor.

## Experimental plate localization • v0.3

1. Install the debug update over v0.2 on an authorized phone and enable airplane mode. Select **Find plate** with OCR off. It also selects NanoDet. Tap **Test vehicle + plate** without opening the camera. Expect **Vehicle + plate passed** with scores about 0.464 (truck) and 0.736 (plate) on a generated silhouette. The blue rectangle contains abstract strokes only. This selected fixture tests the pipeline, not accuracy.
2. Tap **Start camera** only for an authorized target, such as a mock front-facing vehicle with a printed dummy plate. Keep the whole vehicle centred. The first line of results reports total processing time for the sample, including the second model when run. The plate line reports the strongest candidate above 0.50 in upright centre-crop pixels, not preview coordinates. No letters or numbers are read. Plate results never enter a queue or file.
3. Check an empty background, a vehicle without a plate, rotation, stop, background and restart. Compare temperatures, battery and latency over 30 minutes against NanoDet alone. Deselect the plate option to keep vehicle-only testing. Use the previous update if installation fails, never bypass a signature mismatch.
4. This detector targets front-facing vehicles and Chinese plates. The upstream use case lists a minimum plate width of 96 pixels. Resizing tight vehicle crops changes the scale and can cause misses, including on larger plates. Indian layouts, other colours, angles, motorcycles, low light, thermal stability and phone performance still need authorized validation.

### Plate model provenance and numerical check

* [Intel Open Model Zoo manifest](https://github.com/openvinotoolkit/open_model_zoo/blob/1b8ed573991e915937610b99dcc6cdfa4f68de6a/models/intel/vehicle-license-plate-detection-barrier-0106/model.yml) explicitly assigns the repository Apache 2.0 license to vehicle-license-plate-detection-barrier-0106. See Plate-LICENSE.txt and Plate-NOTICE.txt in the assets. The source is the 2023.0 models_bin/1 FP32 MobileNetV2 SSD pair. Direct storage access was blocked. These public copies matched Intel's byte counts and SHA-384 digests before parsing.
  * [XML](https://github.com/sameerchavan06/OPENVino-Codes/blob/3ec0f522b17c295c276570a360f78fab0e1405c4/OpenVINO/Plate_detection/WAY1/models/intel/vehicle-license-plate-detection-barrier-0106/FP32/vehicle-license-plate-detection-barrier-0106.xml) 238,536 bytes, SHA-256 45d82b40f48ce43e61188ed16a140c8a77c4340cf367fc18c491b1f1a1218dd7.
  * [BIN](https://github.com/prekshagohel29/Online_Traffic_Violation/blob/015903589ad88c53bb234965b1a7d18cdbfd1880/models/plates/vehicle-license-plate-detection-barrier-0106.bin) 2,573,388 bytes, SHA-256 f84139f97805d343273e840d47b81c89a7c96c6263226a5622670e66424fb2a1.
* From repository root run `python edge/tools/export_plate.py path/to/model.xml candidate.onnx` with the same-stem BIN. Pinned tools were OpenVINO 2025.2.0, openvino2onnx 1.0.4, ONNX 1.18.0 and ONNX Runtime 1.22.0. The script checks both SHA-384 pins and exports the three inputs to DetectionOutput. Repeated exports can reorder independent nodes. Two local conversions matched by node name and initializer content but differed in file hash. Do not automatically change the app pin. The reviewed plate-0106.bin is 2,667,865 bytes, SHA-256 5eb4f86d7eb2bb6c5c351987f7b5ecc5f399aefcf21706b064812fbe3099a8b3.
* ONNX opset 19, float Placeholder [1,300,300,3], BGR 0–255. Round the highest scoring NanoDet vehicle box outwards, clip to 416×416 and skip dimensions below 32. Resize by nearest pixel centre, stretching to square. For 1,126 anchors use Result_843 offsets [1,4504], Result_844 probabilities [1,3378] and Result_845 priors and variances [1,2,4504]. Choose only the top plate (class 2), decode SSD centre and exponential size with per-axis variances, clip to normalized bounds, then scale and offset into the upright vehicle box. This omits multi-object NMS. One vehicle and at most one candidate per sample, up to two samples per second.
* Run `python edge/tools/plate_reference.py path/to/model.xml` to compare both ONNX graphs with the original Intel FP32 CPU DetectionOutput. Omit the argument for ONNX alone. The generated YUV fixture gives original score 0.73606974 and converted score 0.7360701. Its expected 416-crop xyxy is [198.870,247.755,221.652,254.819]. PlateDetectorTest compares the launcher path and 640×480 rotated synthetic camera input to these values, checks stale results and rejects tampered weights.

## Trained offline vehicle test • v0.2

1. Install the debug update on the authorized test phone and use airplane mode. Select **Detect vehicles locally**. Tap **Test NanoDet offline**. This runs trained weights against a generated silhouette without opening the camera. Expect **NanoDet passed**, truck around 0.499 and elapsed time in ms. This checks reproducibility only. The silhouette is ambiguous and the label is a model prediction.
2. With that option selected, tap **Start camera** and allow camera access for an authorized target. Centre a vehicle in the image. At most twice per second the app displays count, highest scoring class, score, and left/top/right/bottom in pixels of the upright centre 416×416 analysis crop. Objects outside this square are ignored. The preview may crop differently. There is no overlay. A frame smaller than 416 in either dimension cannot run this mode.
3. Try an empty scene, stop and restart, rotate and background the app. Confirm camera release. Check sustained latency, heating, battery and missed detections for 30 minutes before field use. The displayed elapsed time includes packing, inference and decoding, excludes model load and preview rendering, and is independent of the brightness diagnostic.
4. Deselect detection to restore the original self-test. No model file needs to be picked for NanoDet. No plates, OCR, identities, tracking, uploads or saved images in this mode.

### Pinned trained asset and reference

[OpenCV Zoo NanoDet](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet) explicitly licenses **all files in the directory** under Apache 2.0. See the included NanoDet-LICENSE.txt and NanoDet-NOTICE.txt. The README identifies NanoDet-m-plus-1.5x_416 and links RangiLyu/nanodet. Use the actual November 2022 graph contract below, since upstream variants differ. The original training checkpoint was not independently reproduced.

The LFS pointer for object_detection_nanodet_2022nov.onnx pins 3,800,954 bytes and SHA-256 4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186. LFS retrieval was unavailable here. The [GitHub copy](https://github.com/brycedrennan/eulerian-magnification/blob/25a3ee19d095d7ab1654583130f059825cc0d293/eulerian_magnification/models/object_detection_nanodet_2022nov.onnx) matched both before parsing. The APK includes the unchanged bytes as nanodet.bin and checks both before ORT session creation.

* PyTorch export, ONNX opset 11, CPU ORT 1.22.0. One required float input input.1 [1,3,416,416]. The graph also lists default initializers as overridable inputs, which can limit optimization. No overrides supplied.
* Limited-range BT.601 YUV to upright RGB. Use an exact centre crop instead of the Zoo demo's resized letterbox. Apply its RGB pixel means [103.53,116.28,123.675] and divisors [57.375,57.12,58.395].
* Named float outputs [1,N,80] scores and [1,N,32] distances respectively are 792/795, 814/817, 836/839 for strides 8/16/32 and N 2704/676/169. Use top COCO class, keep car/motorcycle/bus/truck above 0.35, softmax expectation over eight bins per side times stride, anchor offset (stride−1)/2. Clip to the crop, apply class-agnostic IoU suppression at 0.60 among vehicles and cap at 100. No top-1000 prefilter.
* Run python tools/nanodet_reference.py from edge with NumPy and onnxruntime 1.22.0. The generated grayscale Y plane with neutral chroma is stored gzip-compressed as vehicle-y.bin. CPU peak at stride 16, anchor 351 gives class 7, score 0.4992333 and xyxy [151.493,182.977,264.772,237.343]. NanoDetTest compares the actual Kotlin path with these values, including a synthetic 640×480 crop rotated 90°. Host CPU results do not measure phone performance or real-world accuracy.

## Try the offline diagnostic

1. Open TRAXIS Edge in airplane mode. Tap **Run offline ONNX self-test** before starting the camera. No camera permission is needed for this check. Expect a pass after two generated frames. Black must yield zero boxes. White must yield exactly the known test box.
2. To try a controlled synthetic target, select **Test ONNX on camera brightness** and tap **Start camera**. Grant permission only in an authorized scene. The same self-test runs first. Cover and uncover the centre of the lens or alternate black and white target cards. The centre brightness indicator should change. It is a diagnostic signal, never a recognition result.
3. Tap **Stop camera**, rotate or background the app. Confirm camera release, then start again. Leave the checkbox off for the ordinary luminance preview. A failed self-test blocks diagnostic startup. No fallback model is loaded.

The live check samples the centre 32×32 pixels of the CameraX analysis crop at most twice per second. It converts YUV to normalized RGB, applies the frame rotation and feeds a reusable tensor to ONNX Runtime. The display reports centre brightness after decoder thresholding and elapsed milliseconds for conversion, inference and decoding. Full-frame Y is an independent luminance sample. Boxes never leave the diagnostic for tracking, storage or delivery.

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
* Inspected wheel metadata lists AGPL-3.0 for ultralytics and MIT for fast-alpr. Neither establishes permission to redistribute all weights. No laptop weights are bundled. Verify licenses, provenance, hashes, output signatures and reference predictions separately for every export and OCR config before bundling. Compare on synthetic or owner-authorized fixtures only. Keep detection, tracking, OCR and evidence selection on the phone.

## Test boundaries

* LumaTest exercises padded rows, pixel stride, offset, crop, odd dimensions and unsigned conversion. CameraActivity samples at most 1024 Y values per frame, limits status updates to twice a second and closes each frame in finally. Frame timestamps are sensor time, never a UTC capture time.
* OfflineQueueTest checks interrupted writes, overflow, FIFO restart and retry. No production storage or transport is attached.
* PlateReadTest mirrors synthetic confidence cases from scripts/check_ocr_scoring.py. Run `python scripts/check_ocr_scoring.py` from the repository root for the laptop reference. This checks review rules only.
* LocalGraphTest runs a test-only ONNX ReduceMean graph on the host JVM using ONNX Runtime 1.22.0. The Android module uses the corresponding Android runtime. LocalGraph accepts only hash-pinned, fixed-shape, single-input and single-output float graphs up to 32 MiB. Supply the digest and shape contract from reviewed application code. Load once on the worker and close after the last inference. Do not load arbitrary files or accept runtime configuration for asset integrity. A model with different types, dynamic dimensions or multiple outputs requires a verified adapter. Only the built-in diagnostic connects to camera frames. File verification uses zero input and a separate short-lived session.

Checkpoint verification used JDK 17.0.13, Gradle 8.9, platform 35 and Build Tools 34.0.0. The debug APK assembled and all 23 host tests passed. The APK signature and launcher were checked with apksigner and aapt. Phone startup, Android native inference, model parity and thermal stability remain unverified.

## Camera frame adapter

RgbInput connects a borrowed CameraX YUV_420_888 frame to LocalGraph on a single worker. It reads row and pixel strides, uses full-image coordinates for chroma, rotates the crop clockwise into a reusable direct float buffer and runs local inference synchronously. It assumes limited-range BT.601 and normalized NCHW RGB. The exact rotated crop must match the model dimensions. This adapter does not resize, letterbox or decode boxes. Validate the actual camera color range, pinned model layout, resize and padding policy before enabling any detector. A test-only ONNX graph computes channel means from synthetic YUV. Its outputs are not detections.

## Local phone intake pilot

The Android launcher stays offline. This branch tests an opt-in FastAPI contract independently of the app. The normal Alembic release chain and dashboard registration still support replay and MJPEG only. The synthetic test applies `backend/proposals/edge_phone.sql` inside a disposable PostgreSQL cluster. This is a local proposal, outside release migrations. Do not apply it to hosted databases.

* The server returns 404 unless TRAXIS_EDGE_ENABLED is exactly 1. The test sets this state in memory. A phone row has source_type phone, source_ref on-device, no recording start time and mode running or stopped. It does not appear in the laptop worker list.
* One credential per camera. The fixture creates a random 32-byte value encoded as 64 lowercase hex digits with an edge_ prefix. Only the SHA-256 digest of the full bearer value is stored in traxis.edge_credentials. Replacing or removing the digest revokes access. Production credential issuance and enrollment remain pending.
* GET /api/edge/cameras/{camera_id} accepts the assigned bearer and returns only id, name, mode, revision and sample_hz. Stopped devices can check configuration. No worker jobs, fleet access, global heartbeat or preview uploads are granted.
* POST /api/edge/cameras/{camera_id}/sightings requires the same bearer, a running camera, X-Camera-Revision matching the captured configuration and fixed Content-Length at most 10 MiB plus 65536 bytes. Use multipart metadata, vehicle and optional plate as described above. PhonePassage requires a matching integer camera_id and an offset-aware ISO timestamp with T, such as 2026-12-25T04:30:00Z. The server supplies the registered name and location. Persist the selected frame's UTC capture time and sensor-relative timestamp through retries. Never substitute receipt time. The API cannot verify phone clock accuracy.
* Phone passage keys are separate from laptop keys. Acknowledge 201 or an identical retry at 200. Hold 409s for reconciliation. Never relabel old evidence with a new revision after relocation. Stop on 401 or 403. Retry transient 503 responses with backoff. Credentials and revision are checked before duplicate lookup and again under a lock before insertion. Each phone upload attempt uses independent private object names. On revocation, upload failure or a losing concurrent retry the API requests deletion of only those attempt paths. A crash, failed deletion or uncertain commit still needs reconciliation. Preserve evidence on uncertain commit.
* The Operations wall labels phone sources separately and suppresses preview requests. No device health or continuous recording is inferred. Other MJPEG-specific analytics remain unchanged.

## Reproduce local checks

Use Python 3.12 with backend/requirements.txt, Playwright Python, Chromium and PostgreSQL 16 initdb and pg_ctl on PATH. Run as a non-root user. The backend tests create a private Unix socket, local tables and synthetic JPEGs. They replace the object store and readiness probe. They never start the production lifespan. Verify PhoneIntake runs, since missing PostgreSQL binaries skip that class.

```sh
PYTHONPATH=backend python -m unittest discover -s backend/tests -v
(cd frontend && npm ci --ignore-scripts && npm run build)
python scripts/check_edge_wall.py
```

The browser check intercepts every request and uses the built dashboard with synthetic responses. The PostgreSQL test exercises the real HTTP routes separately. Full migration history, hosted roles and storage policies, device enrollment, background delivery and physical camera behavior remain outside this checkpoint.

## Offline delivery library

The launcher has no INTERNET permission. The library does not run automatically. Use one EdgeDelivery instance on a serial background executor per camera. Its API has no shared ingest token or default service origin.

1. Supply an approved HTTPS origin and camera ID to Endpoint. Never derive the origin from the bearer or an untrusted QR code. EdgeDelivery.forCamera creates an Android Keystore AES key for that exact origin and camera. Hardware backing depends on the phone.
2. Pair with a separately issued per-camera bearer using pair. This checks the camera ID and configuration over HTTPS before saving the credential and returns the revision. It does not issue credentials or implement operator enrollment. Pairing a stopped camera does not authorize capture. Refresh mode and revision before any future capture integration.
3. Pass the revision, metadata and selected JPEG evidence to enqueue. Validate capture permission, real model output and evidence policy upstream. The adapter checks basic framing and byte limits. The API verifies image decoding. The FIFO rejects overflow at 128 records or 32 MiB of sealed data. Both the credential and records use AES-GCM with distinct authenticated contexts under noBackupFilesDir. Never silently replace an inaccessible key.
4. Call deliverOne for one attempt. It posts a fixed-length multipart body with the original revision, rejects redirects and limits response parsing to 4096 bytes. A matching creation or duplicate acknowledgement removes the head. RETRY retains identical bytes for caller-managed backoff. HOLD retains the head for operator review. REVOKED erases the credential and keeps encrypted records. Local unpair also removes only the credential. Server revocation is a separate operation. A future scheduler must stop on HOLD, REVOKED or UNPAIRED.

EdgeDeliveryTest uses an ephemeral loopback HTTPS certificate and a JVM AES key. It checks camera mismatch, credential persistence, encrypted queue recovery, response handling, byte-identical retries and tamper rejection. No production traffic or camera imagery is involved. The host transport test uses synthetic JPEG framing. The independent PostgreSQL intake tests decode generated JPEGs and mock private object storage. Test real Keystore behavior, pairing UI, retention and transmission on an authorized phone before enabling internet access.

## Model inventory and next phone check

The package versions below come from laptop/requirements.txt and the pinned Python wheels. The laptop installation, weights, OCR alphabet file and their redistribution rights have not been independently verified. The independent NanoDet checkpoint above uses a separate model.

| Stage | Reference | Boundary to verify before enabling |
| --- | --- | --- |
| Vehicle | yolo11n.pt, Ultralytics 8.3.228 (AGPL-3.0 package) | Record the authorized export hash, opset, tensor names, actual input dimensions and output layout. Default imgsz is 640. Compare the laptop's rectangular letterboxing, stride, pad values and color conversion against the selected ONNX input. |
| Plate | fast-alpr 0.4.0 (MIT wrapper), open-image-models >=0.5.1, yolo-v9-t-384-license-plate-end2end | Verify the installed dependency, weight terms, vehicle crop resize and returned box order and units. Apply the constructor threshold 0.4. Check for embedded suppression before adding another pass. |
| OCR | fast-plate-ocr >=1.1.0, cct-xs-v2-global-model | Verify version, rights and matched config hash. Compare configured grayscale or RGB input, dtype and slot probabilities with the reference, including trailing padding, weak characters and conflicts. |
| Tracking | Ultralytics 8.3.228 BYTETracker and bytetrack.yaml, lap >=0.5.12 and <1 | No extra tracking weights. Review code and dependency licenses before porting. Compare high/low/new thresholds 0.25/0.10/0.25, buffer 30, match 0.8, score fusion and frame rate max(1, 3 times sample rate). Preserve IDs across reconnects within one run. |
| Runtime | Laptop ONNX Runtime >=1.19.2, Android 1.22.0 | Record the installed laptop version. Compare CPU reference output before testing acceleration. |

VehicleDecoder is a Kotlin implementation for one candidate export contract. Call it only after verifying a raw float [1,84,N] output with four centre/size channels in input pixels followed by 80 class probabilities. The caller must validate the shape using LocalGraph.Port. A flattened array alone cannot distinguish a transposed tensor. Objectness, logits and end-to-end NMS exports need a different adapter. The decoder uses the highest class first, score above 0.10, COCO classes 2/3/5/7, class-agnostic IoU suppression above 0.70 and a 300-box cap. It returns model-space boxes. Undo padding and scaling, clip to the original crop and restore ROI offsets before tracking.

1. Compare authorized synthetic reference frames at the preprocessed tensor, raw output, decoded boxes and original-frame crop stages. Include a wide frame, a rotated frame, overlapping classes, edge clipping and an empty scene. Save aggregate differences and model hashes without retaining private frames.
2. On a physical phone in airplane mode, open TRAXIS Edge, start the rear camera on a synthetic target, rotate, background and restart. Verify camera release and advancing frame counts. The optional ONNX diagnostic measures brightness only.
3. Once a verified model is connected, repeat for 30 minutes. Record sustained analysis rate, dropped frames, latency, memory, battery and thermal throttling. Check passage IDs and OCR review decisions against the same reference inputs before considering any upload.


## Provisioning and acceptance gates

The brightness asset is a 617-byte ONNX diagnostic generated by `tools/generate_probe.py` with Python ONNX 1.18.0. It has no learned parameters. It averages the 32×32 RGB tensor, inserts that scalar into a fixed synthetic score slot, and reshapes the result to [1,84,1]. This exercises the raw decoder without detecting anything. Regenerate from the edge directory with `python tools/generate_probe.py` and compare the printed SHA-256 with VehiclePipeline.SHA. The loader checks the digest, tensor names, dimensions and types. A replacement asset alone cannot enable inference with a different model.

For a real detector, first establish rights to the export and its distribution, record the provenance, exact hash, input and output signatures and reference preprocessing. Use the review process below for an offline compatibility check. Keep the camera diagnostic independent. Never accept the expected digest from a document provider, intent extras or a server. Before exposing vehicle results, compare archived synthetic inputs against the laptop reference through the complete resize, padding, box remapping and class selection path. Check per-frame latency and heat on the target device. The centre patch used here is inappropriate for full-frame detection. Live tracking and evidence delivery remain disabled.

## Check a local ONNX file offline

The default APK accepts exactly the 202-byte synthetic fixture in `app/src/test/resources/synthetic-check.bin`. It broadcasts the input mean to a detector-shaped output and contains no learned weights. Generate it with `python tools/generate_verifier_fixture.py` using ONNX 1.18.0. Its manifest is embedded at build time. The file itself stays outside the APK. The 617-byte camera diagnostic described above is separate.

### Phone acceptance checklist

1. Copy the fixture to Downloads on an authorized test phone and put the phone in airplane mode. Open TRAXIS Edge. Leave the camera stopped.
2. Tap **Check synthetic file** and choose `synthetic-check.bin`. Expect a message confirming synthetic fixture version 1.0.0 and tensor verification, with no detector activated. No camera permission is needed.
3. Try cancelling, then select a different harmless local file. Expect cancellation or rejection. The app must not display detections, start the camera or send anything. Repeat the valid check.
4. Tap **Run offline ONNX self-test**. The two-frame synthetic test should still pass. Restart the app and confirm it does not resume verification or reopen a document.

### Review an authorized export

Keep the export and its license evidence outside the repository. An independent reviewer must establish provenance, local execution rights, the exact version, an approved license identifier, and the SHA-256 and byte count of the self-contained graph. Do not approve external data references, custom operators, unknown graph provenance or unbounded intermediate allocations. The manifest pin records this decision. It cannot establish legal rights or make an untrusted graph safe.

Use the exact field order and formatting in `app/src/test/resources/synthetic-check.manifest`. The format is ASCII, at most 1024 bytes, one LF after every line, no comments or extra fields. For a detector use model `yolo11n`, a three-part numeric version, license `AGPL-3.0-only` only if confirmed or `LicenseRef-Reviewed-<reference>` linked to the reviewed grant, and usage `offline-verification`. Only static float32 `images` [1,3,640,640] and `output0` [1,84,8400] are supported. Set bytes to the exact decimal size from 1 through 33554432 and sha256 to the lowercase 64-digit digest of the model file. Never include a license key or private token.

From the edge directory build with the independently recorded manifest digest. Use a trusted build and signing process. Replacing a document on the phone cannot update the pin.

```sh
gradle --offline :app:assembleDebug :app:testDebugUnitTest \
  -PedgeApproval=/absolute/path/to/reviewed.manifest \
  -PedgeApprovalSha256="$REVIEWED_MANIFEST_SHA256"
```

The Android picker requests local documents only. **Check local YOLO11n export** verifies length and SHA-256 before ONNX parsing, checks names, types and shapes, then runs one zero-input forward pass and checks finite values and score ranges. The app releases the session and does not save the file or retain access. Verification does not activate detection, establish model accuracy or substitute for the preprocessing and device acceptance tests above. The build validates the manifest pin. The app validates its schema before enabling the picker.
