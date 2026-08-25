import os
import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.core.config import settings
from backend.app.core.database import Base, engine, SessionLocal
from backend.app.core.road_graph import road_graph
from backend.app.core.websocket_manager import ws_manager
from backend.app.api.v1 import api_router
from backend.app.ai_pipeline.pipeline_manager import pipeline_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s]: %(message)s"
)
logger = logging.getLogger("TRAXIS.Main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- Startup ---
    logger.info("Initializing TRAXIS Database Tables...")
    Base.metadata.create_all(bind=engine)
    
    # Sync Road Graph
    db = SessionLocal()
    road_graph.sync_from_db(db)
    db.close()
    
    # Initialize Camera Streams & AI Pipeline
    loop = asyncio.get_running_loop()
    pipeline_manager.set_event_loop(loop)
    pipeline_manager.initialize_cameras()
    pipeline_manager.start()
    logger.info("TRAXIS AI Multi-Camera Pipeline started successfully.")
    
    yield
    
    # --- Shutdown ---
    logger.info("Shutting down TRAXIS AI Pipeline...")
    pipeline_manager.stop()
    logger.info("TRAXIS stopped.")

app = FastAPI(
    title=settings.PROJECT_TITLE,
    description="City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking and Urban Traffic Analytics (BEL Problem Statement Prototype)",
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for Frontend UI
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Static Crops Directory for UI Snapshot Previews
app.mount("/crops", StaticFiles(directory=str(settings.CROPS_DIR)), name="crops")

# Include REST API routes
app.include_router(api_router, prefix=settings.API_V1_STR)

# --- WebSocket Topic Channels ---
@app.websocket("/ws/detections")
async def websocket_detections(websocket: WebSocket):
    await ws_manager.connect(websocket, "detections")
    try:
        while True:
            # Keep-alive ping/pong
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, "detections")

@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    await ws_manager.connect(websocket, "alerts")
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, "alerts")

@app.websocket("/ws/camera-status")
async def websocket_camera_status(websocket: WebSocket):
    await ws_manager.connect(websocket, "camera_status")
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, "camera_status")

@app.get("/")
def root():
    return {
        "system": settings.PROJECT_NAME,
        "title": settings.PROJECT_TITLE,
        "status": "ONLINE",
        "api_docs": "/docs",
        "version": "1.0.0"
    }

@app.get("/health")
def health():
    return {
        "status": "HEALTHY",
        "cameras_active": len(pipeline_manager.streams),
        "database": "CONNECTED",
        "gpu_available": pipeline_manager.ocr_engine.gpu_available if hasattr(pipeline_manager, 'ocr_engine') else False
    }
