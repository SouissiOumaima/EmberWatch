from fastapi.testclient import TestClient

from backend.app.main import app


def test_health():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_both_routers_registered():
    paths = app.openapi()["paths"]
    assert "/alerts" in paths
    assert "/forecasts" in paths
