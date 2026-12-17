from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock
from zipfile import ZipFile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop"))
from upload_queue import UploadQueue


class TestQueue(TestCase):
    def test_quarantine_restart_and_retry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            queue = UploadQueue(root)
            (root / "bad.zip").write_bytes(b"broken")
            queue.drain(None, Mock(), Event())
            self.assertEqual(queue.telemetry()["rejected_uploads"], 1)
            with ZipFile(root / "valid.zip", "w") as archive:
                archive.writestr("metadata.json", '{"camera_id": 4}')
                archive.writestr("vehicle.jpg", b"synthetic")
            for _ in range(8):
                delay = queue.drain(None, Mock(side_effect=RuntimeError("transient")), Event())
            self.assertEqual(delay, 60)
            queue = UploadQueue(root)
            self.assertEqual(queue.telemetry()["queued_uploads"], 1)
            queue.drain(None, Mock(return_value={"id": 10}), Event())
            self.assertIsNotNone(queue.last_success)
            self.assertEqual(queue.telemetry()["queued_uploads"], 0)
