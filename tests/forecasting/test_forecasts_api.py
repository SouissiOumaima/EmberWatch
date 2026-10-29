from fastapi.testclient import TestClient

from backend.app.main import app

FORECAST_ID = "f91a3c7e-52d4-4b8f-a0e1-6c9d2b4f7e30"


def test_list_and_get_forecast():
    client = TestClient(app)
    forecasts = client.get("/forecasts").json()
    assert forecasts[0]["forecast_id"] == FORECAST_ID
    assert client.get(f"/forecasts/{FORECAST_ID}").json()["fire_event_id"] == "evt-0457"
    assert client.get("/forecasts?fire_event_id=unknown").json() == []
