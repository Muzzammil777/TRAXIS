import json
import logging
from typing import List, Dict, Set
from fastapi import WebSocket

logger = logging.getLogger("TRAXIS.WebSocket")

class WebSocketManager:
    """Manages real-time WebSocket connections across different topic channels."""

    def __init__(self):
        self.channels: Dict[str, Set[WebSocket]] = {
            "detections": set(),
            "alerts": set(),
            "camera_status": set(),
            "live_frames": set(),
        }

    async def connect(self, websocket: WebSocket, channel: str):
        await websocket.accept()
        if channel not in self.channels:
            self.channels[channel] = set()
        self.channels[channel].add(websocket)
        logger.info(f"WebSocket client connected to channel: {channel} (Total: {len(self.channels[channel])})")

    def disconnect(self, websocket: WebSocket, channel: str):
        if channel in self.channels and websocket in self.channels[channel]:
            self.channels[channel].remove(websocket)
            logger.info(f"WebSocket client disconnected from channel: {channel}")

    async def broadcast(self, channel: str, message: Dict):
        """Broadcasts a JSON-serializable message to all active clients in the channel."""
        if channel not in self.channels:
            return

        dead_connections = []
        payload = json.dumps(message, default=str)
        for connection in self.channels[channel]:
            try:
                await connection.send_text(payload)
            except Exception as e:
                logger.warning(f"Error sending WebSocket message: {e}")
                dead_connections.append(connection)

        for dead in dead_connections:
            self.disconnect(dead, channel)

ws_manager = WebSocketManager()
