import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from emberwatch.common.contracts import (
    SCHEMA_VERSION,
    Alert,
    Box,
    CameraMeta,
    Forecast,
    Location,
)

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("example", "schema", "model"),
    [
        ("examples/alert.json", "alert.schema.json", Alert),
        ("examples/forecast.json", "forecast.schema.json", Forecast),
    ],
)
def test_example_matches_schema_and_model(example, schema, model):
    record = _load(example)
    jsonschema.Draft202012Validator(_load(schema)).validate(record)
    parsed = model.model_validate(record)
    assert parsed.schema_version == SCHEMA_VERSION


def test_model_dump_validates_against_schema():
    alert = Alert.model_validate(_load("examples/alert.json"))
    dumped = json.loads(alert.model_dump_json())
    jsonschema.Draft202012Validator(_load("alert.schema.json")).validate(dumped)


def test_alert_rejects_non_utc_time():
    record = _load("examples/alert.json")
    record["t_first_detection"] = "2024-07-18T16:24:10+01:00"
    with pytest.raises(ValidationError):
        Alert.model_validate(record)


def test_alert_rejects_inverted_box():
    record = _load("examples/alert.json")
    record["box"] = [100, 100, 50, 200]
    with pytest.raises(ValidationError):
        Alert.model_validate(record)


def test_box_roundtrip():
    box = Box.from_list([10, 20, 30, 60])
    assert box.to_list() == [10, 20, 30, 60]
    assert box.bottom_center == (20, 60)


def test_location_rejects_bad_latitude():
    with pytest.raises(ValidationError):
        Location(lat=95, lon=10, uncertainty_m=100, method="DEM_RAY")


def _csv_header(name: str) -> str:
    return (CONTRACTS / name).read_text(encoding="utf-8").splitlines()[0]


def test_figlib_splits_example_columns():
    assert _csv_header("figlib_splits.example.csv") == "sequence_id,fire_id,camera_id,split"


def test_locate_examples_match_models():
    CameraMeta.model_validate(_load("examples/camera.json"))
    Location.model_validate(_load("examples/location.json"))


def test_m3_predictions_example_columns():
    assert _csv_header("m3_predictions.example.csv") == (
        "schema_version,model_version,sequence_id,fire_id,camera_id,timestamp,offset_s,label,score"
    )
