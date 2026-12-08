"""Relay short-lived camera probes to the laptop worker."""

import re
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from .auth import can_admin, can_ingest


router = APIRouter(prefix="/api")
ALIAS = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
AUTH_PARAMETER = re.compile(r"auth|token|key|pass|secret|sign|session|ticket|jwt|cred|user", re.IGNORECASE)
LOCAL_NETWORKS = tuple(map(ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8",
    "192.0.0.0/29",  # RFC 7335 service continuity prefix. Includes 192.0.0.4.
    "fc00::/7", "::1/128",
)))
TEST_TIMEOUT = 18
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


def live_reference(value: str) -> str:
    if ALIAS.fullmatch(value):
        return value
    if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        raise HTTPException(422, "Enter a stream URL without spaces. Copy the stream path from the phone app.")
    try:
        url = urlsplit(value)
        port = url.port
        if url.netloc.endswith(":"):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Enter a valid IP address and a port from 1 to 65535.") from None
    if url.scheme not in {"http", "https"} or not url.hostname:
        raise HTTPException(422, "Enter a full stream URL beginning with http:// or https://.")
    if url.username is not None or any(AUTH_PARAMETER.search(name) for name, _ in parse_qsl(url.query)):
        raise HTTPException(422, "Use a laptop source alias for URLs with credentials.")
    if "#" in value:
        raise HTTPException(422, "Enter the stream URL without a fragment.")
    try:
        if "%" in url.hostname:
            raise ValueError
        address = ip_address(url.hostname)
    except ValueError:
        raise HTTPException(422, "Enter a valid local IP address from the phone app.") from None
    if not any(address in network for network in LOCAL_NETWORKS):
        raise HTTPException(422, "Use the phone’s local IP address on the same Wi-Fi.")
    if port == 0:
        raise HTTPException(422, "Enter a port from 1 to 65535.")
    host = f"[{address}]" if address.version == 6 else str(address)
    authority = f"{host}:{port}" if port is not None else host
    return urlunsplit((url.scheme, authority, url.path or "/", url.query, ""))


class TestInput(BaseModel):
    source_ref: Reference


class TestResult(BaseModel):
    status: Literal["ok", "unreachable", "no_frame", "unauthorized", "invalid_source"]
    image: str | None = Field(None, max_length=740_000, pattern=r"^[A-Za-z0-9+/]+={0,2}$")


@dataclass
class Probe:
    source_ref: str
    deadline: float
    status: str = "queued"
    image: str | None = None


def probe_json(data, status_code=200):
    return JSONResponse(data, status_code=status_code, headers={"Cache-Control": "private, no-store"})


@router.post("/camera-tests", dependencies=[Depends(can_admin)])
def queue_test(body: TestInput, request: Request):
    reference = live_reference(body.source_ref)
    state = request.app.state
    now = monotonic()
    with state.preview_lock:
        probes = state.camera_tests
        for key in [key for key, probe in probes.items() if probe.deadline <= now]:
            del probes[key]
        if len(probes) >= 12:
            completed = next((key for key, probe in probes.items() if probe.status not in {"queued", "testing"}), None)
            if completed is None:
                raise HTTPException(429, "There are too many queued camera tests. Try again shortly.")
            del probes[completed]
        key = uuid4()
        probes[key] = Probe(reference, now + TEST_TIMEOUT)
    return probe_json({"id": str(key)}, 202)


@router.post("/agent/camera-tests/claim", dependencies=[Depends(can_ingest)])
def claim_test(request: Request):
    state = request.app.state
    now = monotonic()
    with state.preview_lock:
        for key, probe in state.camera_tests.items():
            if probe.status == "queued" and probe.deadline > now:
                probe.status = "testing"
                return probe_json({"id": str(key), "source_ref": probe.source_ref})
    return probe_json(None)


@router.post("/agent/camera-tests/{key}", dependencies=[Depends(can_ingest)])
def finish_test(key: UUID, body: TestResult, request: Request):
    state = request.app.state
    if (body.status == "ok") != bool(body.image):
        raise HTTPException(422, "A successful test requires a JPEG preview.")
    with state.preview_lock:
        probe = state.camera_tests.get(key)
        if probe is None or probe.status != "testing" or probe.deadline <= monotonic():
            raise HTTPException(404, "Camera test expired.")
        probe.status, probe.image = body.status, body.image
        probe.deadline = monotonic() + 60
    return probe_json(None)


@router.get("/camera-tests/{key}", dependencies=[Depends(can_admin)])
def test_status(key: UUID, request: Request):
    state = request.app.state
    with state.preview_lock:
        probe = state.camera_tests.get(key)
        if probe is None or probe.deadline <= monotonic():
            return probe_json({"status": "timeout"})
        return probe_json({"status": probe.status, "image": probe.image})
