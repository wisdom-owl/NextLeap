import imaplib
import re
from datetime import date

import pytest

from backend.alerts import inbox as module
from backend.alerts.inbox import ALERTS_FOLDER, InboxError, main, read_alerts

SINCE = date(2026, 12, 20)


def letter(sender, subject="5 new jobs"):
    return f"From: {sender}\r\nSubject: {subject}\r\n\r\nHello".encode()


class FakeGmail:
    """Stands in for Gmail, and fails on anything that could change an email."""

    letters: list[bytes] = []
    password = "abcdefghijklmnop"

    def __init__(self, host, timeout):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def login(self, address, password):
        if password != self.password:
            raise imaplib.IMAP4.error("Invalid credentials")

    def select(self, name, readonly):
        assert (name, readonly) == ("INBOX", True)
        return "OK", [b"1"]

    def search(self, charset, query):
        sender = re.fullmatch(r'\(FROM "(.+)" SINCE 20-Dec-2026\)', query)[1]
        # Like Gmail, this also finds the text in the sender's name.
        found = [
            str(number).encode()
            for number, text in enumerate(self.letters)
            if sender.encode() in text.splitlines()[0]
        ]
        return "OK", [b" ".join(found)]

    def fetch(self, number, parts):
        assert parts == "(BODY.PEEK[])"
        return "OK", [(b"", self.letters[int(number)]), b")"]


@pytest.fixture(autouse=True)
def gmail(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(module, "load_dotenv", lambda: None)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeGmail)
    monkeypatch.setattr(FakeGmail, "letters", [])
    monkeypatch.setenv("ALERTS_EMAIL", "alerts@example.com")
    monkeypatch.setenv("ALERTS_APP_PASSWORD", "abcd efgh ijkl mnop")
    return FakeGmail


def test_reads_only_the_job_sites(gmail):
    gmail.letters = [
        letter("Naukri <info@naukri.com>", "Naukri jobs"),
        letter("LinkedIn <jobs@mail.linkedin.com>", "LinkedIn jobs"),
        letter("Google <forwarding-noreply@google.com>"),
        letter('"naukri.com" <someone@example.com>'),
        letter("Trick <jobs@notnaukri.com>"),
    ]
    subjects = [alert["Subject"] for alert in read_alerts(SINCE)]
    assert subjects == ["Naukri jobs", "LinkedIn jobs"]


def test_explains_a_missing_setup(monkeypatch):
    monkeypatch.delenv("ALERTS_APP_PASSWORD")
    with pytest.raises(InboxError, match="No inbox for job alerts is set up"):
        read_alerts(SINCE)


def test_explains_a_refused_sign_in(monkeypatch):
    monkeypatch.setenv("ALERTS_APP_PASSWORD", "wrong")
    with pytest.raises(InboxError, match="refused the sign-in") as caught:
        read_alerts(SINCE)
    assert "wrong" not in str(caught.value)


def test_explains_no_connection(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", refuse)
    with pytest.raises(InboxError, match="Check your internet"):
        read_alerts(SINCE)


def test_command_keeps_the_alerts(gmail, monkeypatch, capsys):
    monkeypatch.setattr(module, "date", type("Day", (date,), {"today": lambda: SINCE}))
    monkeypatch.setattr(module, "_DAYS", 0)
    assert main() == 0
    assert "Spam folder" in capsys.readouterr().out
    gmail.letters = [letter("Naukri <info@naukri.com>")]
    assert main() == 0
    assert "1. Naukri <info@naukri.com>: 5 new jobs" in capsys.readouterr().out
    assert b"Hello" in (ALERTS_FOLDER / "1.eml").read_bytes()
