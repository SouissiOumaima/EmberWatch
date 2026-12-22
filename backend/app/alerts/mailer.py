"""E-mails of Saher (password reset), sent by SMTP when it is configured.

Settings come from the environment (a `.env` file is never committed):

- `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`
  (default `SMTP_USER`), `SMTP_SECURITY`: `starttls` (default), `ssl` or `none`.
  Gmail: host `smtp.gmail.com`, port 587, `starttls`, an app password (not the account one).
  Development: Mailpit (`docker run -p 1025:1025 -p 8025:8025 axllent/mailpit`), host
  `localhost`, port 1025, `none`; the messages are read on http://localhost:8025.
- `PUBLIC_URL`: address of the dashboard put in the links (default http://localhost:5173).

Without `SMTP_HOST`, `mail_configured()` is false and the routes say so instead of pretending.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from html import escape
from pathlib import Path
from string import Template

TEMPLATE = Path(__file__).with_name("templates") / "reset_email.html"


def mail_configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def public_url() -> str:
    return os.getenv("PUBLIC_URL", "http://localhost:5173").rstrip("/")


def reset_email(name: str, link: str, minutes: int) -> tuple[str, str, str]:
    """Subject, plain text and HTML of the reset e-mail, in the colours of Saher."""
    subject = "Saher – réinitialisation de votre mot de passe"
    plain = (
        f"Bonjour {name},\n\n"
        "Une réinitialisation du mot de passe de votre compte Saher a été demandée.\n"
        f"Ouvrez ce lien (valable {minutes} minutes, une seule fois) :\n{link}\n\n"
        "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.\n\n"
        "Saher, veille sur nos forêts de jour ; la nuit, la détection est suspendue "
        "(plateforme du projet EmberWatch)."
    )
    html = Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        name=escape(name), link=escape(link), minutes=minutes
    )
    return subject, plain, html


def send_email(to: str, subject: str, plain: str, html: str) -> None:
    """Send one message with the SMTP settings; raises on failure (the caller decides)."""
    host = os.environ["SMTP_HOST"]
    port = int(os.getenv("SMTP_PORT", "587"))
    security = os.getenv("SMTP_SECURITY", "starttls").lower()
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = os.getenv("SMTP_FROM") or user or "saher@localhost"
    message["To"] = to
    message.set_content(plain)
    message.add_alternative(html, subtype="html")
    if security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            host, port, context=ssl.create_default_context(), timeout=15
        )
    else:
        server = smtplib.SMTP(host, port, timeout=15)
    with server:
        if security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if user and password:
            server.login(user, password)
        server.send_message(message)
