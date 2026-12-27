"""Read job alert emails from the Gmail account that is used only for them.

Usage: python -m backend.alerts.inbox

Checks the setup, lists the alerts of the last days and keeps them in data/alerts/.
"""

import email
import imaplib
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from email.message import EmailMessage
from email.policy import default
from email.utils import parseaddr
from pathlib import Path

from dotenv import load_dotenv

ALERTS_FOLDER = Path("data/alerts")
# Other emails are never downloaded, such as Google's own.
SENDERS = ("naukri.com", "linkedin.com", "indeed.com", "cutshort.io")
_HOST = "imap.gmail.com"
_DAYS = 7


class InboxError(Exception):
    """The alerts could not be read. The message is safe to show to the user."""


class NotSetUpError(InboxError):
    """The user has no inbox for job alerts, which is optional."""


def read_alerts(since: date, senders: tuple[str, ...] = SENDERS) -> list[EmailMessage]:
    """Return the job sites' emails that arrived since a day, without changing them."""
    alerts = []
    with _open_inbox() as inbox:
        for sender in senders:
            # In English whatever the computer's language, as Python's default is.
            query = f'(FROM "{sender}" SINCE {since:%d-%b-%Y})'
            numbers = _answer(inbox.search(None, query))[0].split()
            for number in numbers:
                # PEEK leaves the email unread.
                parts = _answer(inbox.fetch(number, "(BODY.PEEK[])"))
                message = email.message_from_bytes(parts[0][1], policy=default)
                if _is_from(message, sender):
                    alerts.append(message)
    return alerts


@contextmanager
def _open_inbox() -> Iterator[imaplib.IMAP4_SSL]:
    load_dotenv()
    address = os.environ.get("ALERTS_EMAIL", "").strip()
    # Google shows it in groups of four letters, with spaces that don't count.
    password = os.environ.get("ALERTS_APP_PASSWORD", "").replace(" ", "")
    if not address or not password:
        raise NotSetUpError(
            "No inbox for job alerts is set up. Add ALERTS_EMAIL and "
            "ALERTS_APP_PASSWORD to backend/.env, as backend/.env.example shows."
        )
    try:
        with imaplib.IMAP4_SSL(_HOST, timeout=30) as inbox:
            try:
                inbox.login(address, password)
            except imaplib.IMAP4.error as exc:
                raise InboxError(
                    "Gmail refused the sign-in. Check ALERTS_EMAIL, and that "
                    "ALERTS_APP_PASSWORD is an app password of that account."
                ) from exc
            _answer(inbox.select("INBOX", readonly=True))
            yield inbox
    except (OSError, imaplib.IMAP4.error) as exc:
        raise InboxError(
            "Could not read the inbox for job alerts. Check your internet "
            "connection and try again."
        ) from exc


def _answer(reply: tuple[str, list]) -> list:
    status, data = reply
    if status != "OK":
        raise imaplib.IMAP4.error(status)
    return data


def _is_from(message: EmailMessage, sender: str) -> bool:
    """Say whether the address itself matches, as a name can contain anything."""
    domain = parseaddr(str(message["From"]))[1].rpartition("@")[2].casefold()
    return domain == sender or domain.endswith(f".{sender}")


def main() -> int:
    try:
        alerts = read_alerts(date.today() - timedelta(days=_DAYS))
    except InboxError as exc:
        print(exc)
        return 1
    ALERTS_FOLDER.mkdir(parents=True, exist_ok=True)
    for number, alert in enumerate(alerts, 1):
        print(f"{number}. {alert['From']}: {alert['Subject']}")
        (ALERTS_FOLDER / f"{number}.eml").write_bytes(alert.as_bytes())
    print(f"The inbox works. It has {len(alerts)} job alerts of the last {_DAYS} days.")
    if not alerts:
        print("If you expected some, look in the account's Spam folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
