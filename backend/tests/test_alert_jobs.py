from datetime import UTC, datetime, timedelta
from email import message_from_string
from email.policy import default
from email.utils import format_datetime

import pytest

from backend.alerts import jobs as module
from backend.alerts.inbox import InboxError
from backend.alerts.jobs import find_alert_jobs, read_indeed
from backend.jobs.links import load_links

NOW = datetime.now(UTC).replace(microsecond=0)
JOB = "Data Engineer\nAcorn Health\nPune, Maharashtra"
LINK = "https://cts.indeed.com/v3/abc"


def alert(job=JOB, link=LINK, sent=NOW):
    date = f"Date: {format_datetime(sent)}\n" if sent else ""
    return message_from_string(
        f"From: Indeed <donotreply@match.indeed.com>\n{date}\n"
        "Is it time to update your profile?\nUpdate profile: https://cts.indeed.com/p\n"
        f"\nHi Asha,\n\nThis could be a match.\n\n{job}\n\n"
        f"View job: {link}\nApply now: {link}2\n\nIndeed\nTerms: {link}3\n",
        policy=default,
    )


@pytest.fixture
def inbox(monkeypatch, tmp_path):
    """The alerts in a fake inbox."""
    monkeypatch.chdir(tmp_path)
    alerts = []
    monkeypatch.setattr(module, "read_alerts", lambda since, senders: alerts)
    return alerts


def test_reads_the_job_of_an_indeed_alert():
    job = read_indeed(alert())
    assert (job.source, job.title, job.company_name, job.location) == (
        "Indeed",
        "Data Engineer",
        "Acorn Health",
        "Pune, Maharashtra",
    )
    assert (job.url, job.posted) == (LINK, NOW)


def test_more_lines_about_the_job_do_not_matter():
    assert read_indeed(alert(f"{JOB}\n₹10,00,000 a year")).title == "Data Engineer"


@pytest.mark.parametrize(
    "change",
    [
        {"job": "Data Engineer\nAcorn Health"},
        {"link": "http://cts.indeed.com/v3/abc"},
        {"link": "https://indeed.com.example.org/abc"},
        {"sent": None},
    ],
)
def test_does_not_guess_when_something_is_missing(change):
    assert read_indeed(alert(**change)) is None


def test_saves_the_jobs_once(inbox):
    inbox.extend([alert(sent=NOW - timedelta(days=1)), alert()])
    assert find_alert_jobs() == ""
    assert find_alert_jobs() == ""
    [job] = load_links().alerts
    assert job.posted == NOW


def test_says_how_many_alerts_could_not_be_read(inbox):
    inbox.extend([alert(), alert("New layout")])
    assert "could not read 1 of 2 job alerts" in find_alert_jobs()
    saved = load_links()
    assert "1 of 2" in saved.alerts_problem
    assert len(saved.alerts) == 1


def test_a_failing_inbox_keeps_the_jobs(inbox, monkeypatch):
    inbox.append(alert())
    find_alert_jobs()

    def fail(since, senders):
        raise InboxError("Gmail refused the sign-in.")

    monkeypatch.setattr(module, "read_alerts", fail)
    assert find_alert_jobs() == "Gmail refused the sign-in."
    assert len(load_links().alerts) == 1


def test_an_inbox_is_optional(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert find_alert_jobs() == ""
    assert load_links().alerts_problem == ""
