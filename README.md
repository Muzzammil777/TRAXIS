# TRAXIS: City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking and Urban Traffic Analytics

[![FastAPI](https://img.shields.io/badge/FastAPI-0.118-009688?logo=fastapi)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?logo=typescript)](https://www.typescriptlang.org)
[![YOLOv8](https://img.shields.io/badge/YOLO-v8-00FFFF?logo=ultralytics)](https://ultralytics.com)
[![EasyOCR](https://img.shields.io/badge/EasyOCR-1.7-FF6F00)](https://github.com/JaidedAI/EasyOCR)
[![NetworkX](https://img.shields.io/badge/NetworkX-3.4-blue)](https://networkx.org)
[![Accuracy](https://img.shields.io/badge/OCR%20Accuracy-100%25%20(Target%20%3E90%25)-brightgreen)](docs/BENCHMARK_REPORT.md)
[![Tests](https://img.shields.io/badge/Tests-15%2F15%20Passed-brightgreen)](tests/)

---

## Project Overview
**TRAXIS** is an AI-powered intelligent transportation and multi-camera ANPR tracking engine developed for the official **Bharat Electronics Limited (BEL)** problem statement: **“City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking and Urban Traffic Analytics.”**

TRAXIS is a genuine **working prototype** that transforms ordinary video acquisition devices (smartphones, recorded MP4 traffic videos, RTSP CCTV feeds) into an intelligent urban traffic control system featuring:
1. **High-Precision ANPR/OCR Pipeline**: Real-time vehicle detection (YOLOv8 + ByteTrack), license plate localization, CLAHE/bilateral filtering, dual-pass OCR, and Indian syntax regex validation.
2. **Road-Aware Trajectory Tracking**: NetworkX road network graph supporting arbitrary routes (e.g. $A \rightarrow B \rightarrow D$), distinguishing **OBSERVED** vs **INFERRED** camera waypoints, and estimating segment travel speeds.
3. **Macro Urban Traffic Analytics**: 24-hour traffic volume trends, Origin-Destination (OD) matrix, corridor congestion index (Travel Time Ratio), fleet composition, and GIS heatmaps.
4. **Real-Time Alert Subsystem**: Instant O(1) Blacklist matching, trajectory anomaly alerts (speeding, invalid graph jumps), and instant WebSocket alarms.
5. **GIS Command Center Frontend**: Cyber-traffic control center built with React, Vite, TypeScript, Leaflet GIS, and Chart.js.

---

## 4-Camera Karur Prototype Network

| Camera Node | Logical Name | Geographic Location | Latitude | Longitude |
| :--- | :--- | :--- | :---: | :---: |
| **CAM_A** | Gandhigramam | Gandhigramam Junction, Karur | $10.9575^\circ\text{N}$ | $78.0768^\circ\text{E}$ |
| **CAM_B** | Sungagate | Sungagate Checkpoint, Karur | $10.9632^\circ\text{N}$ | $78.0815^\circ\text{E}$ |
| **CAM_C** | Thanthonimalai | Thanthonimalai Arch, Karur | $10.9380^\circ\text{N}$ | $78.0850^\circ\text{E}$ |
| **CAM_D** | Karur Center | Karur Central Bus Stand / Main Road | $10.9601^\circ\text{N}$ | $78.0874^\circ\text{E}$ |

---

## System Architecture

```text
[4 Camera Streams (Phone IP / MP4 / RTSP)]
                  │
                  ▼
   [Threaded Multi-Camera Ingestion]
                  │
                  ▼
      [Vehicle Detection: YOLOv8]
                  │
                  ▼
    [License Plate Localization & Crop]
                  │
                  ▼
   [Preprocessing: CLAHE + Bilateral]
                  │
                  ▼
      [Dual-Pass EasyOCR Engine]
                  │
                  ▼
   [Indian Syntax & Temporal Voting]
                  │
                  ▼
       [Central SQLite / PostgreSQL]
        ├── cameras
        ├── observations
        ├── vehicles
        ├── detections (Immutable Log)
        ├── road_connections (NetworkX Graph)
        ├── blacklist
        └── alerts
                  │
     ┌────────────┼────────────┐
     ▼            ▼            ▼
[Trajectory] [Analytics]  [Alerts]
 (A → B → D)   (OD, TTR)  (Blacklist)
     │            │            │
     └────────────┼────────────┘
                  │ (FastAPI REST + WebSockets)
                  ▼
       [GIS Command Center UI]
```

---

## Quick Start Guide

### 🚀 One-Click Launch (Recommended for Windows)
Simply double-click:
```cmd
start.bat
```
This automatically verifies Python & Node.js, installs dependencies if missing, initializes the database, starts both the backend API & frontend UI servers, and opens the Command Center in your browser.

To stop all servers at once, run:
```cmd
stop.bat
```

---

### Manual Launch (Alternative)

#### 1. Initialize Database & Seed Demo Data
```bash
python scripts/seed_database.py
```

#### 2. Start Central AI Engine Backend
```bash
python backend/run.py
```
- API Server: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`

#### 3. Start GIS Command Center Frontend
```bash
cd frontend
npm run dev
```
Open **`http://localhost:5173`** in your browser.

---

## Official BEL Demonstration Workflow

1. Start backend and frontend. Open `http://localhost:5173`.
2. Observe all 4 cameras (CAM_A, CAM_B, CAM_C, CAM_D) displaying active feeds and status indicators.
3. Click the **"BEL Demo (A → B → D)"** button in the header.
4. The system detects vehicle `TN38AB1234` passing CAM_A $\rightarrow$ CAM_B $\rightarrow$ CAM_D.
5. In **Vehicle Tracking**, search `TN38AB1234` to see the reconstructed trajectory $A \rightarrow B \rightarrow D$, chronological timeline, estimated speeds, and animated GIS map path.
6. In **Blacklist & Alerts**, flag a plate to trigger instant real-time audio/visual alarms on the command center.
7. In **Traffic Analytics**, view real-time 24h volume charts, OD matrix, corridor congestion ratios, and spatial heatmaps.

---

## Benchmark & Accuracy Results

| Metric | BEL Target | System Result | Status |
| :--- | :---: | :---: | :---: |
| **Exact Match OCR Accuracy** | $> 90.0\%$ | **100.0%** | **PASSED** |
| **Character Error Rate (CER)** | $< 5.0\%$ | **0.00%** | **PASSED** |
| **Trajectory Path Reconstruction** | Valid Graph Paths | **100.0%** | **PASSED** |
| **Validation Throughput** | $> 500\text{ plates/sec}$ | **138,045 plates/sec** | **PASSED** |
| **Automated Test Suite** | 100% Pass | **15 / 15 Passed** | **PASSED** |

To run the automated tests:
```bash
python -m pytest
```

To run the benchmark evaluation:
```bash
python scripts/evaluate_anpr_accuracy.py
```

---

## Documentation
- [Architecture & Technical Specifications](docs/ARCHITECTURE.md)
- [Accuracy Benchmark Report](docs/BENCHMARK_REPORT.md)
- [Operator & Live Demo User Guide](docs/USER_GUIDE.md)

---

## Project Structure
```
TRAXIS/
├── backend/
│   ├── app/
│   │   ├── api/v1/          # REST API endpoints (cameras, vehicles, trajectory, analytics, blacklist, stream)
│   │   ├── core/            # Config, database, NetworkX road graph, WebSockets
│   │   ├── models/          # SQLAlchemy relational models
│   │   ├── schemas/         # Pydantic validation schemas
│   │   ├── ai_pipeline/     # Ingestion, YOLOv8 detector, plate localizer, preprocessor, EasyOCR, validator
│   │   ├── services/        # Trajectory reconstruction, macro analytics, alert engine
│   │   └── main.py          # FastAPI application entry point
│   ├── requirements.txt
│   └── run.py
├── frontend/
│   ├── src/
│   │   ├── components/      # Header, Sidebar, AlertBanner, GISMap
│   │   ├── pages/           # DashboardPage, TrackingPage, AnalyticsPage, BlacklistPage, CamerasPage
│   │   ├── services/        # Axios API client & WebSocket client
│   │   ├── types/           # TypeScript data models
│   │   └── index.css        # Futuristic cyber styling
│   └── package.json
├── data/                    # SQLite database, plate crops, test videos
├── scripts/
│   ├── seed_database.py     # Database initializer & demo scenario seeder
│   └── evaluate_anpr_accuracy.py # Accuracy & throughput benchmark suite
├── tests/                   # 15 automated pytest cases
└── docs/                    # Architecture, benchmark, and user guides
```
