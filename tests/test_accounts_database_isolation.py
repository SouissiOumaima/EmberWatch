"""The test session never opens the real accounts database (tests/conftest.py)."""

from backend.app.alerts.accounts import accounts_url
from backend.app.config import get_settings


def test_tests_use_a_throw_away_accounts_database():
    real = (get_settings().data_dir / "accounts.sqlite3").as_posix()
    assert real not in accounts_url()
    assert accounts_url().startswith("sqlite:///")
