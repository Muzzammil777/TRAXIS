# TRAXIS: System Architecture & Technical Specification
## City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking and Urban Traffic Analytics
**Authoritative Problem Statement Source:** Bharat Electronics Limited (BEL)

---

## 1. Executive Summary
TRAXIS is an end-to-end multi-tier intelligent transportation platform designed to ingest video streams from distributed camera nodes (smartphones running IP Webcam, recorded MP4 videos, CCTV/RTSP streams), perform real-time vehicle detection and license plate recognition (ANPR/OCR), validate observations across multi-frame consensus windows, maintain persistent cross-camera vehicle identities, reconstruct chronological road-aware trajectories on an interactive GIS map, compute macro urban traffic analytics (OD matrix, volume trends, corridor congestion ratios, heatmaps), and trigger instant blacklist/anomaly alarms via WebSockets.

---

## 2. Architectural Hierarchy & Data Flow

```text
[Camera Node CAM_A/B/C/D]
        │
        ▼ (RTSP / HTTP MJPEG / MP4 Video Loop)
[CameraStreamReader (Threaded Grabbing)]
        │ (camera_id, frame, timestamp, frame_index)
        ▼
[VehicleDetector (YOLOv8 + ByteTrack Tracker)]
        │ (local_track_id, vehicle_type, bbox, vehicle_crop)
        ▼
[PlateDetector (Morphological & Dedicated Plate Bounding Box)]
        │ (plate_bbox, plate_confidence, plate_crop)
        ▼
[PlatePreprocessor (Bilateral Filter + CLAHE + Deskew + Otsu)]
        │ (enhanced_gray, binary_thresh)
        ▼
[OCREngine (EasyOCR Alphanumeric Reader)]
        │ (raw_text, ocr_confidence, char_details)
        ▼
[PlateValidator (Positional Syntax Grammar & Temporal Consensus)]
        │
        ├── Raw Evidence ──► [observations Table]
        │
        └── Validated Event
                │
                ├── Persistent Vehicle Identity ──► [vehicles Table]
                ├── Immutable Detection Event  ──► [detections Table]
                │
                ├── Road Graph Network ──────────► [RoadNetworkGraph (NetworkX)]
                │                                         │
                │                                         ▼
                │                                [TrajectoryService (A → B → D)]
                │
                ├── Urban Flow Aggregator ───────► [AnalyticsService (OD, TTR, Heatmap)]
                │
                └── Blacklist Matcher ───────────► [AlertService & WebSockets]
                                                          │
                                                          ▼
                                              [GIS Command Center Frontend]
```

---

## 3. Core Engine Components

### 3.1 AI Pipeline Engine (`backend/app/ai_pipeline/`)
1. **`camera_stream.py`**: High-throughput threaded frame reader supporting Smartphone IP Webcam (`http://<ip>:8080/video`), recorded MP4 video loops, RTSP H.264 feeds, and USB webcams.
2. **`vehicle_detector.py`**: YOLOv8 neural detector recognizing Cars, Motorcycles, Buses, and Trucks, coupled with centroid/IoU temporal tracking to assign local `track_id`s within a camera field of view.
3. **`plate_detector.py`**: Localizes license plate regions within the lower vehicle crop using aspect-ratio filtering and morphological edge closing.
4. **`preprocessor.py`**: Applies CLAHE for illumination invariance, bilateral filtering to eliminate high-frequency sensor noise, and deskew rotation.
5. **`ocr_engine.py`**: Dual-pass EasyOCR inference using Latin alphanumeric character whitelists.
6. **`validator.py`**: Positional grammar parser enforcing Indian registration formats (`^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$` and Bharat Series `^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$`), resolving character ambiguities (`8 ↔ B`, `0 ↔ O`, `1 ↔ I`, `7 ↔ T`), and performing multi-frame consensus voting before database commit.

### 3.2 Road Network Graph & Trajectory Reconstruction (`backend/app/services/trajectory_service.py`)
- Represents the urban road topology using **NetworkX** with 4 configurable nodes in the Karur region:
  - **CAM_A**: Gandhigramam Junction ($10.9575^\circ\text{N}, 78.0768^\circ\text{E}$)
  - **CAM_B**: Sungagate Checkpoint ($10.9632^\circ\text{N}, 78.0815^\circ\text{E}$)
  - **CAM_C**: Thanthonimalai Arch ($10.9380^\circ\text{N}, 78.0850^\circ\text{E}$)
  - **CAM_D**: Karur Center / Bus Stand ($10.9601^\circ\text{N}, 78.0874^\circ\text{E}$)
- Reconstructs arbitrary routes (e.g. $A \rightarrow B \rightarrow D$) without assuming linear traversal ($A \rightarrow B \rightarrow C \rightarrow D$).
- Distinguishes **OBSERVED** vs **INFERRED** waypoints and computes segment speeds:
  $$\text{Estimated Speed } (S) = \frac{\text{Distance (km)}}{\Delta t \text{ (hours)}}$$

### 3.3 Macro Urban Traffic Analytics (`backend/app/services/analytics_service.py`)
- **Hourly Traffic Flow**: 24-hour volume trend histogram.
- **Corridor Route Segment Load**: Aggregated trip counts and corridor speeds ($A \leftrightarrow B, B \leftrightarrow D, B \leftrightarrow C, C \leftrightarrow D$).
- **Origin-Destination (OD) Matrix**: Dynamic cross-tabulation of trip origin nodes to destination nodes.
- **Travel Time Ratio (TTR) Congestion Index**:
  $$\text{TTR} = \frac{\text{Observed Average Travel Time}}{\text{Free-Flow Expected Travel Time}}$$
  Categorized as Low ($\le 1.15$), Moderate ($1.15 - 1.45$), Heavy ($1.45 - 1.85$), Severe ($> 1.85$).
- **Spatial Heatmap**: Geographically weighted density layer.

### 3.4 Blacklist & Anomaly Subsystem (`backend/app/services/alert_service.py`)
- Instant O(1) hash check on every validated detection against the Blacklist registry.
- Trajectory anomaly detector flagging impossible speeds ($>180\text{ km/h}$), excessive delays ($>4\times\text{ expected time}$), or invalid road network jumps.
- Instant WebSocket push notifications to `/ws/alerts` for live visual popups and audio alarms.

---

## 4. Database Relational Schema
The central relational database is structured in SQLite (easily migratable to PostgreSQL/PostGIS):
1. **`cameras`**: Camera ID, name, GPS lat/lon, stream source URL, stream mode, active status.
2. **`vehicles`**: Persistent vehicle identity, unique license plate number, vehicle type, first seen, last seen, detection counter.
3. **`observations`**: Raw AI inference evidence layer with frame index, confidence, and validation status.
4. **`detections`**: Permanent immutable historical event log with timestamp, camera ID, vehicle FK, plate number, OCR confidence, and crop image paths.
5. **`road_connections`**: Graph edges with road names, distances in km, and expected free-flow travel times.
6. **`blacklist`**: Flagged vehicles with reason, severity rating (Low/Medium/High/Critical), and active status.
7. **`alerts`**: Real-time and historical rule-triggered alerts with lifecycle states (`NEW`, `ACKNOWLEDGED`, `RESOLVED`).
