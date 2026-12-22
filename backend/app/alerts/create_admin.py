"""Create an admin account of Saher on the server, without the demonstration accounts.

With `EMBERWATCH_DEMO_ACCOUNTS=0` the account database starts empty, and sign-ups wait for an
admin: this command creates that first admin (or another one) directly in the database of
`ACCOUNTS_DATABASE_URL`. The password is typed twice and never shown, or read from the first
line of standard input with `--password-stdin` (for a script); it is never stored in the code
or on the command line. The account is active at once and the creation is written to the
audit log.

    python -m backend.app.alerts.create_admin --name "Nom Prénom" --email nom@exemple.org
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable

from backend.app.alerts.accounts import AccountError, AccountStore, accounts_url


def read_password(prompt: Callable[[str], str] = getpass.getpass) -> str:
    first = prompt("Mot de passe : ")
    if prompt("Mot de passe (encore) : ") != first:
        raise AccountError(422, "les deux mots de passe diffèrent")
    return first


def main(
    argv: list[str] | None = None,
    store: AccountStore | None = None,
    prompt: Callable[[str], str] = getpass.getpass,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True, help="Nom affiché.")
    parser.add_argument("--email", required=True, help="Adresse e-mail, aussi l'identifiant.")
    parser.add_argument(
        "--password-stdin", action="store_true", help="Lire le mot de passe sur l'entrée standard."
    )
    args = parser.parse_args(argv)
    # No demonstration accounts here: this command is for a real database.
    store = store or AccountStore(accounts_url(), seed_demo=False)
    try:
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
        else:
            password = read_password(prompt)
        account = store.create_admin(args.name, args.email, password)
    except AccountError as error:
        print(f"Refusé : {error.detail}.", file=sys.stderr)
        return 1
    store.audit("ligne de commande", "compte", "compte admin créé", account.username)
    print(f"Compte admin actif : {account.username}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
