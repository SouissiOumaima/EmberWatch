"""First admin of an account database without the demonstration accounts (create_admin)."""

import io

import pytest

from backend.app.alerts import create_admin
from backend.app.alerts.accounts import AccountStore

STRONG = "motdepasse-solide-42"


def empty_store():
    return AccountStore("sqlite://", seed_demo=False)


def test_first_admin_from_the_command_line_on_an_empty_database(capsys):
    store = empty_store()
    assert store.list() == []
    typed = iter([STRONG, STRONG])
    code = create_admin.main(
        ["--name", "Responsable", "--email", "Resp@Exemple.org"],
        store=store,
        prompt=lambda _: next(typed),
    )
    assert code == 0 and "resp@exemple.org" in capsys.readouterr().out
    (account,) = store.list()
    assert (account.role, account.status, account.reviewed_by) == (
        "admin",
        "active",
        "ligne de commande",
    )
    assert store.authenticate("resp@exemple.org", STRONG).role == "admin"
    assert any(e.action == "compte admin créé" for e in store.audit_log())


def test_first_admin_password_from_stdin(monkeypatch):
    store = empty_store()
    monkeypatch.setattr("sys.stdin", io.StringIO(STRONG + "\n"))
    code = create_admin.main(
        ["--name", "R", "--email", "r@exemple.org", "--password-stdin"], store=store
    )
    assert code == 0 and store.authenticate("r@exemple.org", STRONG).role == "admin"


@pytest.mark.parametrize(
    "typed, reason",
    [(["court", "court"], "trop faible"), ([STRONG, STRONG + "x"], "diffèrent")],
)
def test_first_admin_refuses_a_weak_or_mistyped_password(capsys, typed, reason):
    store = empty_store()
    answers = iter(typed)
    code = create_admin.main(
        ["--name", "R", "--email", "r@exemple.org"], store=store, prompt=lambda _: next(answers)
    )
    assert code == 1 and reason in capsys.readouterr().err
    assert store.list() == []


def test_first_admin_never_takes_an_existing_address(capsys):
    store = empty_store()
    store.create_admin("R", "r@exemple.org", STRONG)
    typed = iter([STRONG, STRONG])
    code = create_admin.main(
        ["--name", "R2", "--email", "r@exemple.org"], store=store, prompt=lambda _: next(typed)
    )
    assert code == 1 and "existe déjà" in capsys.readouterr().err
    assert len(store.list()) == 1
