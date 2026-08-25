import cv2
import time
import logging
import threading
import urllib.request
import numpy as np
from typing import Optional, Tuple, Dict, Any
from datetime import datetime

logger = logging.getLogger("TRAXIS.CameraStream")

# Global lock to ensure only one camera thread claims physical webcam Device 0 on Windows
_WEBCAM_LOCK = threading.Lock()
_WEBCAM_CLAIMED_BY: Optional[str] = None

class CameraStreamReader:
    """Threaded stream reader supporting Smartphone IP streams, MP4 files, RTSP, and Webcams with HTTP snapshot fallback."""

    def __init__(self, camera_id: str, stream_url: str, stream_type: str = "SMARTPHONE_IP", fps_target: int = 15):
        self.camera_id = camera_id
        self.stream_url = self._normalize_url(stream_url, stream_type)
        self.stream_type = stream_type.upper()
        self.fps_target = fps_target
        
        self.cap: Optional[cv2.VideoCapture] = None
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.lock = threading.Lock()
        
        self.current_frame: Optional[np.ndarray] = None
        self.frame_index = 0
        self.last_frame_time = 0.0
        self.is_connected = False
        self.error_count = 0
        self.reconnect_delay = 4.0 # seconds
        self.fps_actual = 0.0
        self.frame_count_fps = 0
        self.fps_start_time = time.time()
        self.use_http_fallback = False
        self.is_standby_mode = False

    def _normalize_url(self, url: str, stype: str) -> str:
        clean = str(url).strip()
        if not clean or clean in ["0", "STANDBY", "NONE", "null", "undefined"]:
            if clean == "0" and stype.upper() == "WEBCAM":
                return "0"
            return "STANDBY"
        if stype.upper() == "SMARTPHONE_IP" and clean.startswith("http://"):
            if ":8080" in clean and not any(clean.endswith(ext) for ext in ["/video", "/shot.jpg", "/live", ".mjpeg"]):
                clean = clean.rstrip("/") + "/shot.jpg"
        return clean

    def _generate_synthetic_standby_frame(self) -> np.ndarray:
        """Generates a clean dark HUD standby frame with live clock and grid."""
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[:] = (15, 23, 42) # Cyber slate

        # Draw grid
        for y in range(0, 360, 40):
            cv2.line(frame, (0, y), (640, y), (25, 35, 55), 1)
        for x in range(0, 640, 40):
            cv2.line(frame, (x, 0), (x, 360), (25, 35, 55), 1)

        cv2.circle(frame, (320, 180), 30, (6, 182, 212), 1)
        cv2.line(frame, (320, 140), (320, 220), (6, 182, 212), 1)
        cv2.line(frame, (280, 180), (360, 180), (6, 182, 212), 1)

        ts_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " UTC"
        cv2.putText(frame, f"TRAXIS NODE: {self.camera_id}", (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (56, 189, 248), 2)
        cv2.putText(frame, "STATUS: STANDBY MONITORING", (20, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (52, 211, 153), 1)
        cv2.putText(frame, ts_str, (20, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (148, 163, 184), 1)
        return frame

    def _open_capture(self) -> bool:
        """Opens stream reader depending on stream type and URL."""
        global _WEBCAM_CLAIMED_BY

        if self.stream_url == "STANDBY" or self.stream_type == "STANDBY":
            self.is_standby_mode = True
            self.is_connected = True
            with self.lock:
                self.current_frame = self._generate_synthetic_standby_frame()
            return True

        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

        source = self.stream_url
        if str(source).isdigit():
            source = int(source)

        # 1. Smartphone HTTP IP Streams (Direct /shot.jpg HTTP reader)
        if self.stream_type == "SMARTPHONE_IP" or str(source).startswith("http://"):
            logger.info(f"[{self.camera_id}] Connecting to Smartphone IP Webcam via HTTP: {source}")
            self.use_http_fallback = True
            test_img = self._fetch_http_snapshot()
            if test_img is not None:
                logger.info(f"[{self.camera_id}] ✅ Connected to Smartphone stream successfully!")
                self.is_connected = True
                self.is_standby_mode = False
                self.error_count = 0
                with self.lock:
                    self.current_frame = test_img.copy()
                return True
            else:
                logger.warning(f"[{self.camera_id}] ⚠️ Waiting for smartphone stream at {source} (Make sure 'Start server' is running in IP Webcam app)...")
                self.is_standby_mode = True
                self.is_connected = False
                with self.lock:
                    self.current_frame = self._generate_synthetic_standby_frame()
                return False

        # 2. Physical Webcam Device Index
        if isinstance(source, int):
            with _WEBCAM_LOCK:
                if _WEBCAM_CLAIMED_BY is not None and _WEBCAM_CLAIMED_BY != self.camera_id:
                    self.is_standby_mode = True
                    self.is_connected = True
                    with self.lock:
                        self.current_frame = self._generate_synthetic_standby_frame()
                    return True
                _WEBCAM_CLAIMED_BY = self.camera_id

            try:
                self.cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
                if self.cap is not None and self.cap.isOpened():
                    ret, test_frame = self.cap.read()
                    if ret and test_frame is not None:
                        with self.lock:
                            self.current_frame = test_frame.copy()
                        self.is_connected = True
                        self.is_standby_mode = False
                        self.error_count = 0
                        logger.info(f"[{self.camera_id}] Physical webcam connected successfully.")
                        return True
            except Exception as e:
                logger.warning(f"[{self.camera_id}] Webcam open error: {e}")

            self.is_standby_mode = True
            self.is_connected = True
            with self.lock:
                self.current_frame = self._generate_synthetic_standby_frame()
            return True

        # 3. Video File or RTSP
        try:
            self.cap = cv2.VideoCapture(str(source))
            if self.cap is not None and self.cap.isOpened():
                ret, test_frame = self.cap.read()
                if ret and test_frame is not None:
                    with self.lock:
                        self.current_frame = test_frame.copy()
                    self.is_connected = True
                    self.is_standby_mode = False
                    self.error_count = 0
                    return True
        except Exception:
            pass

        self.is_standby_mode = True
        self.is_connected = True
        with self.lock:
            self.current_frame = self._generate_synthetic_standby_frame()
        return True

    def start(self):
        """Starts background reader thread."""
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()

    def stop(self):
        """Stops background reader thread."""
        global _WEBCAM_CLAIMED_BY
        self.running = False
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        with _WEBCAM_LOCK:
            if _WEBCAM_CLAIMED_BY == self.camera_id:
                _WEBCAM_CLAIMED_BY = None
        self.is_connected = False
        logger.info(f"[{self.camera_id}] Stream stopped.")

    def _fetch_http_snapshot(self) -> Optional[np.ndarray]:
        """Fetches single JPEG snapshot via HTTP (for IP Webcam /shot.jpg or /video)."""
        url = self.stream_url
        if "/video" in url:
            url = url.replace("/video", "/shot.jpg")
        elif not url.endswith(".jpg"):
            url = url.rstrip("/") + "/shot.jpg"

        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
            with urllib.request.urlopen(req, timeout=1.2) as resp:
                arr = np.asarray(bytearray(resp.read()), dtype=np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                return img
        except Exception:
            return None

    def _capture_loop(self):
        """Continuous frame reading loop with auto-reconnection and loop handling."""
        self._open_capture()

        frame_interval = 1.0 / max(1, self.fps_target)

        while self.running:
            loop_start = time.time()

            if self.use_http_fallback:
                # HTTP snapshot reader for IP Webcam
                frame = self._fetch_http_snapshot()
                if frame is not None:
                    with self.lock:
                        self.current_frame = frame.copy()
                        self.frame_index += 1
                        self.last_frame_time = time.time()
                        self.frame_count_fps += 1
                        self.is_connected = True
                        self.is_standby_mode = False
                        self.error_count = 0
                else:
                    self.error_count += 1
                    if self.error_count > 5:
                        self.is_standby_mode = True
                        with self.lock:
                            self.current_frame = self._generate_synthetic_standby_frame()
                    time.sleep(0.4)
                    if self.error_count % 15 == 0:
                        self._open_capture()
                    continue

            elif self.is_standby_mode:
                standby_frame = self._generate_synthetic_standby_frame()
                with self.lock:
                    self.current_frame = standby_frame
                    self.frame_index += 1
                    self.last_frame_time = time.time()
                    self.frame_count_fps += 1
                    self.is_connected = True
                
                if self.stream_url != "STANDBY" and self.frame_index % 60 == 0:
                    self._open_capture()

            else:
                if not self.is_connected or self.cap is None or not self.cap.isOpened():
                    time.sleep(self.reconnect_delay)
                    self._open_capture()
                    continue

                try:
                    ret, frame = self.cap.read()
                except Exception:
                    ret, frame = False, None

                if not ret or frame is None:
                    if self.stream_type == "VIDEO_FILE" and self.cap is not None:
                        try:
                            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        except Exception:
                            pass
                        time.sleep(0.05)
                        continue

                    self.error_count += 1
                    if self.error_count > 5:
                        self.is_standby_mode = True
                    time.sleep(0.1)
                    continue

                with self.lock:
                    self.current_frame = frame.copy()
                    self.frame_index += 1
                    self.last_frame_time = time.time()
                    self.frame_count_fps += 1

            # Update FPS measurement
            if time.time() - self.fps_start_time >= 2.0:
                self.fps_actual = self.frame_count_fps / (time.time() - self.fps_start_time)
                self.frame_count_fps = 0
                self.fps_start_time = time.time()

            # Throttle loop
            elapsed = time.time() - loop_start
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    def get_latest_frame(self) -> Tuple[bool, Optional[Any], Dict[str, Any]]:
        """Returns the most recent frame in a thread-safe manner with metadata."""
        with self.lock:
            if self.current_frame is None:
                standby = self._generate_synthetic_standby_frame()
                return True, standby, {"camera_id": self.camera_id, "status": "STANDBY", "is_connected": True, "is_standby": True}
            
            metadata = {
                "camera_id": self.camera_id,
                "frame_index": self.frame_index,
                "timestamp": datetime.utcnow(),
                "fps_actual": round(self.fps_actual, 1),
                "is_connected": self.is_connected,
                "stream_type": self.stream_type,
                "stream_url": self.stream_url,
                "is_standby": self.is_standby_mode
            }
            return True, self.current_frame.copy(), metadata
