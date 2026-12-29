import httpx
from fastapi import HTTPException


class EvidenceStore:
    def __init__(self, url: str, bucket: str, secret: str):
        headers = {"apikey": secret}
        if secret.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {secret}"
        self.client = httpx.Client(base_url=f"{url.rstrip('/')}/storage/v1/", headers=headers, timeout=20)
        self.bucket = bucket

    def check_private_bucket(self):
        result = self.request("GET", f"bucket/{self.bucket}", timeout=4)
        if not result.is_success or result.json().get("public") is not False:
            raise HTTPException(503, "Configure a private evidence bucket.")

    def request(self, method, path, **kwargs):
        try:
            return self.client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise HTTPException(503, "Evidence storage is unavailable.") from None

    def upload(self, path: str, content: bytes):
        result = self.request(
            "POST", f"object/{self.bucket}/{path}", content=content,
            headers={"Content-Type": "image/jpeg", "x-upsert": "false", "Cache-Control": "no-store"},
        )
        if result.is_success:
            return
        # Supabase versions differ in their response status for existing objects.
        if result.status_code in {400, 409}:
            existing = self.request("GET", f"object/authenticated/{self.bucket}/{path}")
            if existing.is_success and existing.content == content:
                return
        raise HTTPException(503, "Evidence upload failed.")

    def discard_attempt(self, paths: list[str]):
        result = self.request("DELETE", f"object/{self.bucket}", json={"prefixes": paths})
        if not result.is_success:
            raise HTTPException(503, "Evidence cleanup failed.")

    def download(self, path: str) -> bytes:
        result = self.request("GET", f"object/authenticated/{self.bucket}/{path}")
        if not result.is_success:
            raise HTTPException(503, "The saved evidence image is unavailable.")
        return result.content
