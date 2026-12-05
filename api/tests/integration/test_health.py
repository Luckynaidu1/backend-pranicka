from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_v1():
    res = client.get("/v1/health")
    assert res.status_code == 200
    assert res.json().get("status") == "ok"


def test_health_enterprise():
    res = client.get("/api/health/v1/health")
    assert res.status_code == 200


def test_ready_v1():
    res = client.get("/v1/ready")
    assert res.status_code in (200, 503)
    body = res.json()
    assert "postgres" in body