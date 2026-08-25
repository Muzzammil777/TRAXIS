# TRAXIS: Quick Start & Live Demonstration Guide
## Step-by-Step Instructions for Evaluators & Operators

---

## 1. Prerequisites
- Python 3.10+
- Node.js v18+ / v20+ / v22+
- Any modern web browser (Chrome / Edge / Firefox)

---

## 2. Starting the Platform

### Step 1: Initialize Database & Seed Demo Data
Open a terminal in the project root:
```bash
python scripts/seed_database.py
```
This automatically initializes `data/traxis.db`, creates all relational tables, seeds the 4 Karur camera nodes (A, B, C, D), loads the road graph topology, and populates initial historical activity for macro analytics.

---

### Step 2: Start the Central AI Engine Backend
```bash
python backend/run.py
```
The FastAPI backend will start on:
- API Server: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`
- Real-time WebSockets: `ws://localhost:8000/ws/detections`, `ws://localhost:8000/ws/alerts`

---

### Step 3: Start the Modern GIS Command Center Frontend
Open a second terminal:
```bash
cd frontend
npm run dev
```
Open your browser at:
**`http://localhost:5173`**

---

## 3. Configuring Camera Feeds

### Option A: Using Smartphone as an ANPR Camera (Mode 1)
1. Install **IP Webcam** (Android) or **IP Camera Lite** (iOS) from the app store on your smartphone.
2. Connect your smartphone to the same Wi-Fi network as your computer.
3. Open the app and tap **"Start server"**.
4. Note the URL displayed on your phone screen (e.g. `http://192.168.1.105:8080/video`).
5. On the TRAXIS Dashboard, navigate to **Camera Manager** $\rightarrow$ Click **"Configure Source"** on `CAM_A` $\rightarrow$ Select `Smartphone IP Stream` $\rightarrow$ Paste the stream URL $\rightarrow$ Click **"Save Configuration"**.
6. The live phone feed will immediately stream into the TRAXIS AI engine for vehicle detection, plate localization, and OCR recognition.

### Option B: Using Recorded MP4 Traffic Videos (Mode 2)
1. Place your recorded traffic video in `data/sample_videos/cam_a.mp4`.
2. In **Camera Manager**, configure the stream URL to `data/sample_videos/cam_a.mp4` with stream type `Recorded Video File`.
3. The video will loop continuously and process actual frames in real-time.

---

## 4. Running the Official BEL Demonstration Sequence

1. Open the GIS Command Center at `http://localhost:5173`.
2. Observe the 4-Camera Video Grid showing active statuses for **CAM_A (Gandhigramam)**, **CAM_B (Sungagate)**, **CAM_C (Thanthonimalai Arch)**, and **CAM_D (Karur Center)**.
3. Click the blue **"BEL Demo (A → B → D)"** button in the top navigation header.
4. **Step 1:** The vehicle `TN38AB1234` is detected at Camera A. The live ticker updates and logs the event in the database.
5. **Step 2:** The vehicle is next detected at Camera B.
6. **Step 3:** The vehicle bypasses Camera C and is detected at Camera D.
7. **Step 4:** Navigate to the **Vehicle Tracking** tab.
   - The reconstructed trajectory is displayed as **`CAM_A → CAM_B → CAM_D`** (NOT forced through C).
   - The GIS Map draws the animated cyan trajectory route between Gandhigramam, Sungagate, and Karur Center.
   - Segment speeds, travel time, and chronological stops are displayed.
8. **Step 5:** Navigate to **Blacklist & Alerts**.
   - Flag `TN38AB1234` as "Reported Stolen Vehicle".
   - Trigger the simulation again or detect the vehicle at Camera D.
   - An immediate red **CRITICAL BLACKLIST ALERT** pop-up alarm triggers on the dashboard with full metadata and snapshot reference.
9. **Step 6:** Navigate to **Traffic Analytics** to inspect the 24-hour volume trends, OD matrix, corridor congestion indices, and spatial density heatmaps.

---

## 5. Running the Automated Testing & Evaluation Suite

### Run All 15 Unit & Integration Tests:
```bash
python -m pytest
```

### Run the ANPR Accuracy & Trajectory Benchmark Suite:
```bash
python scripts/evaluate_anpr_accuracy.py
```
This evaluates exact match OCR accuracy ($>90\%$), Character Error Rate, path reconstruction, and throughput.
