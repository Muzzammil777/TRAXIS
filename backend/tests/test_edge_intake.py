"""HTTP integration tests on disposable PostgreSQL, with no application lifespan or network."""
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from secrets import token_hex
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from starlette.datastructures import State

from traxis.api import app
from traxis.auth import session_digest
from traxis.db import Camera, Location, Sighting


@unittest.skipUnless(which("initdb") and which("pg_ctl"), "PostgreSQL binaries required")
class PhoneIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        data = Path(root.name) / "cluster"
        subprocess.run(["initdb", "-D", data, "-U", "postgres", "-A", "trust",
                        "--no-locale", "-E", "UTF8"], check=True, stdout=subprocess.DEVNULL)
        ctl = ["pg_ctl", "-D", data, "-w"]
        subprocess.run(ctl + ["-l", str(data / "log"), "-o",
                              f"-k {root.name} -c listen_addresses=''", "start"], check=True)
        cls.addClassCleanup(subprocess.run, ctl + ["stop", "-m", "fast"], check=True)
        cls.engine = create_engine("postgresql+psycopg://postgres@/postgres", connect_args={"host": root.name})
        cls.addClassCleanup(cls.engine.dispose)
        with cls.engine.begin() as db:
            db.exec_driver_sql("CREATE SCHEMA traxis; CREATE ROLE anon; CREATE ROLE authenticated")
            for table in (Location, Camera, Sighting):
                table.__table__.create(db)
            db.exec_driver_sql("""
                ALTER TABLE traxis.cameras ADD CONSTRAINT cameras_source_type
                    CHECK (source_type IN ('replay','mjpeg'));
                CREATE TABLE traxis.camera_calibrations(camera_id bigint, revision integer,
                    configuration jsonb, configured_at timestamptz);
            """)
            db.exec_driver_sql((Path(__file__).parents[1] / "proposals/edge_phone.sql").read_text())

    def setUp(self):
        self.device = "edge_" + token_hex(32)
        self.laptop = token_hex(32)
        self.store = Mock()
        state = State()
        state.engine = self.engine
        state.edge_enabled = True
        state.readiness = SimpleNamespace(probe=lambda: {"status": "ready"})
        state.store = self.store
        state.tokens = {"ingest": self.laptop}
        state.auth_mode = "legacy"
        state.case_staff = state.reviewer = None
        state.camera_revisions, state.previews, state.preview_lock = {}, {}, Lock()
        swap = patch.object(app, "state", state)
        swap.start()
        self.addCleanup(swap.stop)
        self.client = TestClient(app)  # no context manager, so no production lifespan
        self.addCleanup(self.client.close)
        with self.engine.begin() as db:
            db.exec_driver_sql("""
                TRUNCATE traxis.locations RESTART IDENTITY CASCADE;
                INSERT INTO traxis.locations(name) VALUES ('Synthetic');
                INSERT INTO traxis.cameras(name,location_id,source_type,source_ref,sample_hz,mode)
                VALUES ('Gate',1,'phone','on-device',1,'running'), ('Other',1,'phone','on-device',1,'running'),
                       ('Video',1,'replay','test.mp4',1,'running'), ('Stream',1,'mjpeg','ALIAS',1,'running')
            """)
            db.execute(text("INSERT INTO traxis.edge_credentials VALUES(1,:digest)"),
                       {"digest": session_digest(self.device)})
        self.path = "/api/edge/cameras/1"
        self.headers = {"Authorization": "Bearer " + self.device, "X-Camera-Revision": "0"}
        self.meta = dict(camera_id=1, camera="Untrusted", clip_sha256="a"*64, first_frame=0,
                         track_id=1, passage_start_ms=0, timestamp_ms=100, frame_count=1,
                         captured_at="2026-12-25T10:00:00+05:30", read_status="unreadable")
        stream = BytesIO()
        Image.new("RGB", (8, 8)).save(stream, "JPEG")
        self.jpeg = stream.getvalue()

    def post(self, path=None, headers=None, image=None, **changes):
        return self.client.post(path or self.path + "/sightings", headers=headers or self.headers,
                                data={"metadata": json.dumps(self.meta | changes)},
                                files={"vehicle": ("frame.jpg", image or self.jpeg, "image/jpeg")})

    def test_scope_and_denial_before_upload(self):
        config = self.client.get(self.path, headers=self.headers)
        self.assertEqual(config.json(), dict(id=1, name="Gate", mode="running", revision=0, sample_hz=1))
        self.assertIn("no-store", config.headers["cache-control"])
        self.assertEqual(self.client.get(self.path).status_code, 401)
        self.assertEqual(self.client.get("/api/edge/cameras/2", headers=self.headers).status_code, 403)
        self.assertEqual(self.post("/api/edge/cameras/2/sightings", camera_id=2).status_code, 403)
        self.assertEqual(self.post(camera_id=None).status_code, 422)
        for camera_id in (2, 3, 4):
            self.assertEqual(self.post(camera_id=camera_id).status_code, 403)
        self.assertEqual(self.post(headers={"Authorization": "Bearer " + self.laptop}).status_code, 401)
        self.assertEqual(self.post("/api/sightings").status_code, 401)
        self.assertEqual(self.client.get("/api/agent/cameras", headers=self.headers).status_code, 401)
        for path in ("/api/agent/heartbeat", "/api/agent/cameras/2/preview", "/api/agent/camera-tests/claim"):
            self.assertEqual(self.client.post(path, headers=self.headers).status_code, 401)
        app.state.edge_enabled = False
        self.assertEqual(self.post().status_code, 404)
        self.store.upload.assert_not_called()

    def test_capture_time_and_idempotency(self):
        created = self.post()
        self.assertEqual(created.status_code, 201, created.text)
        duplicate = self.post()
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.json(), {"created": False, "id": created.json()["id"]})
        self.assertEqual(self.post(frame_count=2).status_code, 409)
        self.store.upload.assert_called_once()
        self.store.discard_attempt.assert_not_called()
        with self.engine.begin() as db:
            row = db.execute(text("SELECT * FROM traxis.sightings")).one()
            self.assertEqual(row.camera, "Gate")
            self.assertEqual(row.observed_at, datetime(2026, 12, 25, 4, 30, tzinfo=timezone.utc))
            db.execute(text("DELETE FROM traxis.edge_credentials"))
        self.assertEqual(self.post().status_code, 403)

    def test_invalid_evidence_and_stale_revision(self):
        for value in (None, 123456, "2026-12-25T10:00:00"):
            self.assertEqual(self.post(captured_at=value).status_code, 422)
        self.assertEqual(self.post(image=b"bad jpeg").status_code, 422)
        self.assertEqual(self.post(raw_ocr="TEST").status_code, 422)
        self.assertEqual(self.post(headers=self.headers | {"X-Camera-Revision": "1"}).status_code, 409)
        with self.engine.begin() as db:
            db.execute(text("UPDATE traxis.cameras SET mode='stopped' WHERE id=1"))
        self.assertEqual(self.post().status_code, 409)
        with self.engine.begin() as db:
            db.execute(text("UPDATE traxis.cameras SET deleted_at=now() WHERE id=1"))
        self.assertEqual(self.post().status_code, 403)
        self.store.upload.assert_not_called()

    def test_legacy_label_cannot_occupy_phone_passage_key(self):
        laptop = {"Authorization": "Bearer " + self.laptop}
        legacy = self.post("/api/sightings", laptop, camera_id=None, camera="camera-id:1", captured_at=None)
        self.assertEqual(legacy.status_code, 201)
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post("/api/sightings", laptop).status_code, 422)

    def test_request_bounds_and_readiness(self):
        self.assertEqual(self.post(unexpected="extra").status_code, 422)
        self.assertEqual(self.post(headers=self.headers | {"Content-Length": "11000000"}).status_code, 413)
        self.assertEqual(self.post(headers=self.headers | {"Transfer-Encoding": "chunked"}).status_code, 411)
        app.state.readiness = SimpleNamespace(probe=lambda: {"status": "unavailable"})
        self.assertEqual(self.post().status_code, 503)
        self.store.upload.assert_not_called()

    def test_location_change_invalidates_pending_evidence(self):
        admin = token_hex(32)
        app.state.tokens["admin"] = admin
        with self.engine.begin() as db:
            db.exec_driver_sql("INSERT INTO traxis.locations(name) VALUES ('New site')")
        with patch("traxis.auth.audit_access"):
            reply = self.client.post("/api/cameras/1/details", json={"name": "New", "location_id": 2},
                                     headers={"Authorization": "Bearer " + admin})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(self.post().status_code, 409)
        self.store.upload.assert_not_called()
        self.assertEqual(self.client.get(self.path, headers=self.headers).json()["revision"], 1)
        self.assertNotIn(1, app.state.camera_revisions)

    def test_misbound_credential_cannot_authorize_laptop_sources(self):
        with self.engine.begin() as db:
            db.exec_driver_sql("UPDATE traxis.edge_credentials SET camera_id=4 WHERE camera_id=1")
        self.assertEqual(self.client.get("/api/edge/cameras/4", headers=self.headers).status_code, 403)
        self.assertEqual(self.post("/api/edge/cameras/4/sightings", camera_id=4).status_code, 403)
        self.store.upload.assert_not_called()

    def test_revoked_during_storage(self):
        def revoke(*args):
            with self.engine.begin() as db:
                db.execute(text("DELETE FROM traxis.edge_credentials"))
        self.store.upload.side_effect = revoke
        self.assertEqual(self.post().status_code, 403)
        self.store.discard_attempt.assert_called_once_with([self.store.upload.call_args.args[0]])
        with self.engine.connect() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM traxis.sightings")), 0)

    def test_competing_duplicate_preserves_winning_image(self):
        def finish_other_attempt(*args):
            self.store.upload.side_effect = None
            self.assertEqual(self.post().status_code, 201)

        self.store.upload.side_effect = finish_other_attempt
        self.assertEqual(self.post().status_code, 200)
        loser, winner = (call.args[0] for call in self.store.upload.call_args_list)
        self.assertNotEqual(loser, winner)
        self.store.discard_attempt.assert_called_once_with([loser])
        with self.engine.connect() as db:
            self.assertEqual(db.execute(text("SELECT vehicle_path FROM traxis.sightings")).scalar_one(), winner)

    def test_failed_cleanup_preserves_rejection_and_retry_uses_fresh_path(self):
        self.store.upload.side_effect = HTTPException(503, "Unavailable")
        self.store.discard_attempt.side_effect = HTTPException(503, "Unavailable")
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.post().status_code, 503)
        failed_path = self.store.upload.call_args.args[0]
        self.store.discard_attempt.assert_called_once_with([failed_path])
        self.store.upload.side_effect = None
        self.assertEqual(self.post().status_code, 201)
        self.assertNotEqual(failed_path, self.store.upload.call_args.args[0])
        self.store.discard_attempt.assert_called_once()

    def test_laptop_preserves_mjpeg_and_replay_only(self):
        laptop = {"Authorization": "Bearer " + self.laptop}
        reply = self.client.get("/api/agent/cameras", headers=laptop)
        self.assertEqual([row["id"] for row in reply.json()], [3, 4])
        self.assertEqual(self.post("/api/sightings", laptop).status_code, 422)
        self.assertEqual(self.post("/api/sightings", laptop, captured_at=None).status_code, 422)
        self.assertEqual(self.post("/api/sightings", laptop, camera_id=3, captured_at=None).status_code, 201)
        self.assertEqual(self.post("/api/sightings", laptop, camera_id=4).status_code, 201)
        self.assertEqual(self.post("/api/sightings", laptop, camera_id=4, captured_at=None).status_code, 422)
