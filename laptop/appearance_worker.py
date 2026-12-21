"""Low-priority CPU worker for operator-initiated photo searches."""

import argparse
from base64 import b64decode
from io import BytesIO
import os
from pathlib import Path
from time import sleep

import httpx
from PIL import Image

from appearance_model import AppearanceModel, MODEL

from camera_worker import api_client
from process_clip import VEHICLE_CLASSES, WEIGHTS, YOLO


def archive_crop(photo, detector):
    results = detector.predict(photo, classes=VEHICLE_CLASSES, conf=.45, device="cpu", verbose=False)[0].boxes
    # Historical vehicle evidence is a scene image. A multi-vehicle scene
    # does not reliably identify which crop belongs to the saved passage.
    if len(results) != 1:
        return None
    x0, y0, x1, y1 = results.xyxy[0].int().tolist()
    if min(x1 - x0, y1 - y0) < 32:
        return None
    return photo.crop((max(0, x0), max(0, y0), min(photo.width, x1), min(photo.height, y1)))


def run(base, token, model, detector):
    with api_client(base, token, 25) as client:
        while True:
            try:
                response = client.post("api/agent/appearance/claim")
                response.raise_for_status()
                job = response.json()["job"]
                if job is None:
                    sleep(3)
                    continue
                if MODEL != job["model_version"]:
                    raise RuntimeError("Laptop and API appearance model versions differ.")
                with Image.open(BytesIO(b64decode(job["image"], validate=True)), formats=["JPEG"]) as source:
                    photo = source.convert("RGB")
                if job["kind"] == "archive":
                    photo = archive_crop(photo, detector)
                embedding = model.embed(photo) if photo is not None else None
                result = client.post(f"api/agent/appearance/{job['lease']}/complete", json={"embedding": embedding})
                if result.status_code != 409:
                    result.raise_for_status()
                print("Finished appearance comparison." if embedding else "Skipped an ambiguous camera image.", flush=True)
                sleep(.5)
            except httpx.HTTPStatusError as failure:
                if failure.response.status_code in (401, 403, 404):
                    raise SystemExit("Check worker access and enable TRAXIS_PHOTO_SEARCH on the API.") from None
                print("Appearance service unavailable. Retrying.", flush=True)
                sleep(4)
            except (httpx.RequestError, ValueError, OSError):
                print("Appearance job failed. Retrying after the lease expires.", flush=True)
                sleep(4)


def main():
    from dotenv import load_dotenv
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--model", required=True, type=Path)
    args = parser.parse_args()
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("TRAXIS_INGEST_TOKEN", "").strip()
    if not token:
        parser.error("Set TRAXIS_INGEST_TOKEN in laptop/.env or the process environment.")
    torch.set_num_threads(1)
    if hasattr(os, "nice"):
        os.nice(10)
    appearance_model = AppearanceModel(args.model)
    if not WEIGHTS.is_file():
        parser.error("Install the TRAXIS vehicle weights from the README.")
    detector = YOLO(str(WEIGHTS))
    try:
        run(args.api, token, appearance_model, detector)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
