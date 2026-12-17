"""Keep queued evidence across restarts, quarantining permanent failures."""
from datetime import datetime, timezone
import json
from shutil import disk_usage
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile


class UploadQueue:
    def __init__(self, directory):
        self.directory = directory
        self.last_success = None
        self.retry_delay = 1
        self.io_error = False

    def telemetry(self):
        return {
            "queued_uploads": sum(1 for _ in self.directory.glob("*.zip")),
            "rejected_uploads": sum(1 for _ in self.directory.glob("*.rejected")),
            "low_disk": disk_usage(self.directory).free < 512 * 1024**2,
            "last_upload_at": self.last_success,
            "queue_error": self.io_error,
        }

    def drain(self, client, submit, stopped):
        try:
            paths = sorted(self.directory.glob("*.zip"), key=lambda path: path.stat().st_mtime)
            for path in paths:
                if stopped.is_set():
                    break
                try:
                    with ZipFile(path) as archive:
                        data = json.loads(archive.read("metadata.json"))
                        if not isinstance(data, dict) or "camera_id" not in data:
                            raise ValueError("Missing camera")
                        candidate = SimpleNamespace(vehicle=archive.read("vehicle.jpg"),
                            plate=archive.read("plate.jpg") if "plate.jpg" in archive.namelist() else None)
                except (BadZipFile, KeyError, ValueError, RuntimeError, EOFError):
                    path.replace(path.with_suffix(".rejected"))
                    print("Damaged queue item isolated for inspection.", flush=True)
                    continue
                try:
                    reply = submit(client, data, candidate)
                    if not isinstance(reply, dict) or not isinstance(reply.get("id"), int):
                        raise ValueError("Missing acknowledgement")
                except (RuntimeError, ValueError) as error:
                    if any(f"(HTTP {code})" in str(error) for code in (409, 413, 422)):
                        path.replace(path.with_suffix(".rejected"))
                        print("Rejected sighting retained for inspection.", flush=True)
                        continue
                    print("Upload pending. Check API connectivity and worker access.", flush=True)
                    return self.backoff()
                self.last_success = datetime.now(timezone.utc).isoformat()
                path.unlink()
                print(f"Camera {data['camera_id']} saved sighting {reply['id']}.", flush=True)
        except OSError:
            self.io_error = True
            print("Check access to the evidence queue and available disk space.", flush=True)
            return self.backoff()
        self.io_error = False
        self.retry_delay = 1
        return 1

    def backoff(self):
        self.retry_delay = min(60, self.retry_delay * 2)
        return self.retry_delay
