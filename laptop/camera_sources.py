"""Laptop-only replay and HTTP/MJPEG readers."""

import asyncio
from contextlib import aclosing
import math
import os
from time import monotonic
from urllib.parse import unquote, urlsplit

import cv2
import httpx
import numpy as np

from process_clip import CLIPS, clip_digest


def replay_frames(reference, stopped):
    path = (CLIPS / reference).resolve()
    if not path.is_relative_to(CLIPS.resolve()) or not path.is_file():
        raise ValueError("Replay file unavailable.")
    digest = clip_digest(path)
    capture = cv2.VideoCapture(str(path))
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not capture.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Replay could not be decoded.")
        started = monotonic()
        last_ms = -1
        index = 0
        while not stopped.is_set():
            ok, frame = capture.read()
            if not ok:
                if index == 0:
                    raise ValueError("Replay contains no frames.")
                break
            timestamp = capture.get(cv2.CAP_PROP_POS_MSEC)
            if not math.isfinite(timestamp) or timestamp <= last_ms:
                timestamp = index * 1000 / fps
            timestamp_ms = max(last_ms, round(timestamp))
            if stopped.wait(max(0, started + timestamp_ms / 1000 - monotonic())):
                break
            yield index, timestamp_ms, frame, digest
            index += 1
            last_ms = timestamp_ms
    finally:
        capture.release()


class CameraSourceError(ValueError):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


def mjpeg_url(reference):
    value = reference if "://" in reference else os.getenv(f"TRAXIS_CAMERA_{reference}", "")
    try:
        url = httpx.URL(value)
        if url.scheme not in {"http", "https"} or not url.host:
            raise ValueError
    except (httpx.InvalidURL, ValueError):
        raise CameraSourceError("invalid_source") from None
    parts = urlsplit(str(url))
    auth = None
    if parts.username is not None:
        auth = (unquote(parts.username), unquote(parts.password or ""))
        url = url.copy_with(username=None, password=None)
    return url, auth


async def mjpeg_images(reference, stopped, malformed=lambda: None):
    url, auth = mjpeg_url(reference)
    buffer = bytearray()
    previous = None
    async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
        try:
            response = await asyncio.wait_for(
                client.send(client.build_request("GET", url), auth=auth, stream=True), timeout=3)
        except (httpx.RequestError, asyncio.TimeoutError):
            raise CameraSourceError("unreachable") from None
        try:
            if response.status_code in {401, 403}:
                raise CameraSourceError("unauthorized")
            if not response.is_success or "multipart/x-mixed-replace" not in response.headers.get("content-type", "").lower():
                raise CameraSourceError("no_frame")
            last_frame = monotonic()
            async for chunk in response.aiter_bytes():
                if stopped.is_set():
                    return
                if monotonic() - last_frame > 4:
                    raise CameraSourceError("no_frame")
                buffer.extend(chunk)
                while buffer:
                    start = buffer.find(b"\xff\xd8")
                    if start < 0:
                        del buffer[:-1]
                        break
                    if start:
                        del buffer[:start]
                    end = buffer.find(b"\xff\xd9", 2)
                    # Resynchronise when a truncated multipart frame eats the next JPEG.
                    restart = buffer.find(b"\xff\xd8", 2, end if end >= 0 else len(buffer))
                    if restart >= 0 and b"Content-Type:" in buffer[:restart]:
                        malformed()
                        del buffer[:restart]
                        continue
                    if end > 6_000_000 or (end < 0 and len(buffer) > 6_000_000):
                        malformed()
                        raise CameraSourceError("no_frame")
                    if end < 0:
                        break
                    data = bytes(buffer[:end + 2])
                    del buffer[:end + 2]
                    if data == previous:
                        continue
                    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                    if frame is None:
                        malformed()
                    else:
                        previous = data
                        last_frame = monotonic()
                        yield frame
        except (httpx.RequestError, cv2.error):
            raise CameraSourceError("no_frame") from None
        finally:
            await response.aclose()


async def read_first_mjpeg_frame(reference, stopped):
    async with aclosing(mjpeg_images(reference, stopped)) as frames:
        try:
            return await asyncio.wait_for(anext(frames), timeout=6)
        except (asyncio.TimeoutError, StopAsyncIteration):
            raise CameraSourceError("no_frame") from None


def mjpeg_frames(reference, stopped, malformed=lambda: None):
    loop = asyncio.new_event_loop()
    frames = mjpeg_images(reference, stopped, malformed)
    try:
        while not stopped.is_set():
            try:
                yield loop.run_until_complete(anext(frames))
            except StopAsyncIteration:
                return
    finally:
        loop.run_until_complete(frames.aclose())
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()
