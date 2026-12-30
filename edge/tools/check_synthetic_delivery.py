"""Replay only the host test's fictional multipart on a disposable local phone API."""

import base64
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from shutil import which
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from PIL import Image
from sqlalchemy import text
import test_edge_intake


class SyntheticDelivery(test_edge_intake.PhoneIntake):
    @patch("traxis.api.populate_matches")
    @patch("traxis.api.match_sighting")
    def test_wire(self, _review, _matches):
        # Inherit the existing isolated Unix-socket PostgreSQL and fake private store.
        report = Path(
            "edge/app/build/test-results/testDebugUnitTest/TEST-org.traxis.edge.SyntheticDeliveryTest.xml"
        )
        suite = ElementTree.parse(report).getroot()
        for key in ("errors", "failures", "skipped"):
            self.assertEqual(suite.get(key), "0")
        prefix = "SYNTHETIC_MULTIPART="
        (encoded,) = [
            line[len(prefix) :]
            for line in suite.findtext("system-out").splitlines()
            if line.startswith(prefix)
        ]
        body = base64.b64decode(encoded, validate=True)
        self.assertLess(len(body), 65536)
        self.assertTrue(body.startswith(b"--"))
        boundary = body.split(b"\r\n", 1)[0][2:].decode("ascii")
        self.assertRegex(boundary, r"^[a-f0-9-]{36}$")
        headers = {
            **self.headers,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }

        def send(payload=body, path=self.path, revision="0"):
            return self.client.post(
                path + "/sightings",
                content=payload,
                headers={**headers, "X-Camera-Revision": revision},
            )

        auth = {"Authorization": self.headers["Authorization"]}
        config = self.client.get(self.path, headers=auth)
        self.assertEqual(config.status_code, 200)
        self.assertEqual(
            {key: config.json()[key] for key in ("id", "revision", "mode")},
            {"id": 1, "revision": 0, "mode": "running"},
        )
        self.assertEqual(self.client.get("/api/edge/cameras/2", headers=auth).status_code, 403)
        self.assertEqual(send(path="/api/edge/cameras/2").status_code, 403)
        self.assertEqual(send(revision="1").status_code, 409)
        self.store.upload.assert_not_called()
        created = send()
        self.assertEqual(created.status_code, 201, created.text)
        self.assertTrue(created.json()["created"])
        replay = send()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), {"id": created.json()["id"], "created": False})
        self.assertEqual(body.count(b"TEST42"), 1)
        self.assertEqual(send(body.replace(b"TEST42", b"TEST43")).status_code, 409)
        self.assertEqual(self.store.upload.call_count, 2)
        for call, part, size in zip(
            self.store.upload.call_args_list,
            ["vehicle", "plate"],
            [(160, 100), (60, 18)],
        ):
            fixture = Path(f"edge/app/src/main/assets/synthetic-6-{part}.jpg")
            self.assertEqual(call.args[1], fixture.read_bytes())
            with Image.open(BytesIO(call.args[1])) as image:
                self.assertEqual(image.size, size)
                image.verify()
        with self.engine.connect() as db:
            record = db.execute(text("SELECT * FROM traxis.sightings")).one()
            self.assertEqual(
                (record.camera_id, record.raw_ocr, record.read_status),
                (1, "TEST42", "uncertain"),
            )
            self.assertEqual((record.frame_count, record.timestamp_ms), (3, 500))
            self.assertEqual(
                record.captured_at,
                datetime(2026, 12, 1, 10, 0, 0, 500000, tzinfo=timezone.utc),
            )

        with self.engine.begin() as db:
            db.execute(text("DELETE FROM traxis.edge_credentials WHERE camera_id=1"))
        self.assertEqual(self.client.get(self.path, headers=auth).status_code, 403)
        self.assertEqual(send().status_code, 403)
        self.assertEqual(self.store.upload.call_count, 2)


if __name__ == "__main__":
    if not which("initdb") or not which("pg_ctl"):
        raise SystemExit("Local PostgreSQL test binaries required")
    unittest.main(defaultTest="SyntheticDelivery.test_wire")
