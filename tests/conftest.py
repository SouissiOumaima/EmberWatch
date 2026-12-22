"""Shared test setup: never write to the real accounts database.

Without `ACCOUNTS_DATABASE_URL`, the API opens `data/accounts.sqlite3`, the database of the
person running the tests: decision tests would add audit lines to it. Every test session gets a
throw-away database instead; tests that need their own still set the variable themselves.
"""

import pytest


@pytest.fixture(autouse=True, scope="session")
def _throw_away_accounts_database(tmp_path_factory):
    from backend.app.alerts.accounts import get_account_store

    mp = pytest.MonkeyPatch()
    path = tmp_path_factory.mktemp("accounts") / "accounts.sqlite3"
    mp.setenv("ACCOUNTS_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    get_account_store.cache_clear()
    yield path
    get_account_store.cache_clear()
    mp.undo()
