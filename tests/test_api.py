import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)

def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["system"] == "TRAXIS"
    assert data["status"] == "ONLINE"

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "HEALTHY"
    assert "database" in data

def test_get_cameras_api():
    response = client.get("/api/v1/cameras")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 4
    cam_ids = [c["camera_id"] for c in data]
    assert "CAM_A" in cam_ids
    assert "CAM_B" in cam_ids
    assert "CAM_C" in cam_ids
    assert "CAM_D" in cam_ids

def test_get_trajectory_api():
    # Insert demo trip for testing
    client.post("/api/v1/stream/simulate-demo-trip", params={"plate_number": "TN38AB1234", "vehicle_type": "CAR"})
    
    response = client.get("/api/v1/trajectory/TN38AB1234")
    assert response.status_code == 200
    data = response.json()
    assert data["plate_number"] == "TN38AB1234"
    assert "trips" in data
    assert len(data["trips"]) > 0
    assert "CAM_A" in data["trips"][0]["route_summary"]

def test_get_analytics_api():
    response = client.get("/api/v1/analytics/macro")
    assert response.status_code == 200
    data = response.json()
    assert "total_detections_today" in data
    assert "camera_volumes" in data
    assert "od_matrix" in data
    assert "heatmap_data" in data

def test_blacklist_api():
    # Fetch
    res = client.get("/api/v1/blacklist")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

    # Create
    post_res = client.post("/api/v1/blacklist", json={
        "plate_number": "KA01XY9988",
        "reason": "Test API Flag",
        "severity": "HIGH",
        "status": "ACTIVE"
    })
    assert post_res.status_code == 200
    created = post_res.json()
    bl_id = created["blacklist_id"]

    # Delete
    del_res = client.delete(f"/api/v1/blacklist/{bl_id}")
    assert del_res.status_code == 200
