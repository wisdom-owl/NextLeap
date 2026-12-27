"""Find the jobs in alert emails, for the list of link-only jobs."""

import re
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit

from pydantic import ValidationError

from backend.alerts.inbox import InboxError, NotSetUpError, read_alerts
from backend.jobs.links import LinkJob, add_alert_jobs, change_links

# As freehire.me is searched for a week too.
_DAYS = 7
# Its emails that suggest one job. Other senders can't be read yet.
_INDEED = "match.indeed.com"
_INDEED_LINK = re.compile(r"View job: (https://\S+)")


def find_alert_jobs() -> str:
    """Read the inbox and save the jobs of new alerts. Returns the problem, if any.

    The inbox is optional, so having none is not a problem.
    """
    problem = ""
    try:
        alerts = read_alerts(date.today() - timedelta(days=_DAYS), (_INDEED,))
    except NotSetUpError:
        alerts = []
    except InboxError as exc:
        alerts, problem = [], str(exc)
    jobs = [job for alert in alerts if (job := read_indeed(alert))]
    add_alert_jobs(jobs)
    if unread := len(alerts) - len(jobs):
        problem = (
            f"NextLeap could not read {unread} of {len(alerts)} job alerts from "
            "Indeed. Open your inbox for job alerts to see them."
        )
    with change_links() as saved:
        saved.alerts_problem = problem
    return problem


def read_indeed(alert: EmailMessage) -> LinkJob | None:
    """Return the job, or None if the email doesn't look as expected.

    The title, company and location are the first lines of the paragraph above the
    link to the job.
    """
    body = alert.get_body(("plain",))
    if body is None:
        return None
    text = "\n".join(line.strip() for line in body.get_content().splitlines())
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", text)]
    for above, paragraph in zip(paragraphs, paragraphs[1:], strict=False):
        link = _INDEED_LINK.match(paragraph)
        lines = above.split("\n")
        if link is None or len(lines) < 3 or not _is_indeed(link[1]):
            continue
        try:
            return LinkJob(
                source="Indeed",
                title=lines[0],
                company_name=lines[1],
                location=lines[2],
                url=link[1],
                posted=_arrival(alert),
            )
        except ValidationError:
            return None
    return None


def _is_indeed(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host == "indeed.com" or host.endswith(".indeed.com")


def _arrival(alert: EmailMessage) -> datetime | None:
    sent = alert["Date"].datetime if alert["Date"] else None
    # Without a time zone, an email's time is in UTC.
    return sent.replace(tzinfo=UTC) if sent and sent.tzinfo is None else sent
