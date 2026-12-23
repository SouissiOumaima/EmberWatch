"""The PostGIS alert tables import and match what service_db writes, without a database.

Guards against a regression where backend/app/alerts/models.py was overwritten (by a copy of
config.py), which broke ALERTS_BACKEND=postgres while every in-memory test stayed green.
"""

import json
import uuid

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("geoalchemy2")

from sqlalchemy import CheckConstraint, String  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.schema import CreateTable  # noqa: E402

from backend.app.alerts import service_db  # noqa: E402
from backend.app.alerts.models import AlertRow, DecisionRow  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from emberwatch.common.contracts import Alert  # noqa: E402


def test_service_db_imports_the_tables():
    assert service_db.AlertRow is AlertRow
    assert service_db.DecisionRow is DecisionRow
    assert hasattr(service_db, "PostgresAlertService")


def test_table_names():
    assert AlertRow.__tablename__ == "alerts"
    assert DecisionRow.__tablename__ == "alert_decisions"


def test_decision_reason_code_column():
    column = DecisionRow.__table__.c.reason_code
    assert isinstance(column.type, String)
    assert column.type.length == 32
    assert column.nullable
    # the list of codes is not frozen yet: no CHECK constraint on the table
    assert not [c for c in DecisionRow.__table__.constraints if isinstance(c, CheckConstraint)]


@pytest.mark.parametrize("table", [AlertRow.__table__, DecisionRow.__table__])
def test_postgres_ddl_compiles(table):
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert f"CREATE TABLE {table.name}" in ddl


def test_example_alert_maps_to_a_row():
    path = get_settings().contracts_dir / "examples" / "alert.json"
    alert = Alert.model_validate(json.loads(path.read_text(encoding="utf-8")))
    row = service_db._to_row(alert)  # fails if a column used by service_db is missing
    assert row.alert_id == alert.alert_id
    assert row.camera_id == alert.camera_id


def test_decision_row_accepts_the_fields_service_db_writes():
    row = DecisionRow(
        alert_id=uuid.uuid4(),
        decision="DISMISS",
        reason_code="CLOUD",
        reason="low cloud on ridge",
        operator="operator-1",
    )
    assert row.reason_code == "CLOUD"
