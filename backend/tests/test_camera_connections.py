import unittest

from fastapi import HTTPException

from traxis.camera_connections import live_reference
from traxis.operations import CameraInput


class CameraConnectionTests(unittest.TestCase):
    def test_service_continuity_address_can_be_tested_and_saved(self):
        url = "http://192.0.0.4:8080/video"
        self.assertEqual(live_reference(url), url)
        camera = CameraInput(name="Phone", location_id=1, source_type="mjpeg", source_ref=url)
        self.assertEqual(camera.source_ref, url)

    def test_public_addresses_remain_outside_the_allowlist(self):
        for address in ("192.0.0.9", "8.8.8.8"):
            with self.subTest(address=address), self.assertRaises(HTTPException) as failure:
                live_reference(f"http://{address}:8080/video")
            self.assertEqual(failure.exception.status_code, 422)
