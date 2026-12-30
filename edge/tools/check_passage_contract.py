"""Exercise the real phone intake parser locally with a synthetic JVM selection only."""

from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from traxis import api
from traxis.edge import Phone


def jpeg(image):
    buffer = BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def main():
    report = Path(
        "edge/app/build/test-results/testDebugUnitTest/TEST-org.traxis.edge.PassageTrackerTest.xml"
    )
    suite = ElementTree.parse(report).getroot()
    assert suite.get("failures") == suite.get("errors") == "0"
    prefix = "SYNTHETIC_PASSAGE="
    (payload,) = [
        line[len(prefix) :]
        for line in suite.findtext("system-out").splitlines()
        if line.startswith(prefix)
    ]
    meta = json.loads(payload)
    assert meta["camera_id"] == 7 and meta["camera"] == "Synthetic"
    assert (
        meta["timestamp_ms"] == 500
        and meta["captured_at"] == "2026-12-01T10:00:00.500Z"
    )
    assert (
        meta["first_frame"] == 5 and meta["track_id"] == 1 and meta["frame_count"] == 3
    )
    assert meta["read_status"] == "uncertain" and meta["raw_ocr"] == "TEST42"

    # Only this fictional frame is materialized. Both JPEGs stay in memory.
    scene = Image.new("RGB", (2400, 480), "white")
    draw = ImageDraw.Draw(scene)
    draw.rectangle((5, 0, 104, 89), fill="gray")
    draw.rectangle((10, 50, 69, 67), fill="white")
    draw.text((12, 51), "TEST42", fill="black")
    vehicle = jpeg(scene)
    plate = jpeg(scene.crop((10, 50, 70, 68)))
    fields = {"vehicle": ("vehicle.jpg", vehicle, "image/jpeg")}
    phone = Phone(7, 9, "synthetic")
    client = TestClient(api.app)  # No lifespan, sockets, database or external storage.
    try:
        with patch.dict(
            api.app.dependency_overrides, {api.authorize_phone: lambda: phone}
        ), patch.object(
            api.app.state,
            "readiness",
            SimpleNamespace(probe=lambda: {"status": "ready"}),
            create=True,
        ), patch.object(
            api, "save_passage", return_value={"id": 1, "created": True}
        ) as save:

            def send(metadata):
                return client.post(
                    "/api/edge/cameras/7/sightings",
                    data={"metadata": metadata},
                    files=fields,
                )

            assert send(payload).status_code == 422  # Missing required plate crop.
            fields["plate"] = ("plate.jpg", plate, "image/jpeg")
            assert send(json.dumps(dict(meta, camera_id=8))).status_code == 403
            assert (
                send(
                    json.dumps(dict(meta, captured_at="2026-12-01T10:00:00"))
                ).status_code
                == 422
            )
            save.assert_not_called()
            response = send(payload)
            assert response.status_code == 201, response.text
            save.assert_called_once()
            _, passage, full, crop, scope = save.call_args.args
            assert (
                passage.raw_ocr == "TEST42"
                and full == vehicle
                and crop == plate
                and scope == phone
            )
            print(
                "Synthetic selection passed phone parser. Missing crop, wrong camera and naive time rejected."
            )
    finally:
        client.close()


if __name__ == "__main__":
    main()
