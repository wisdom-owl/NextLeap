"""Say what came of the user's applications, and keep each report."""

import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from backend.applications.excel import write_table
from backend.applications.store import Application, load_applications
from backend.apply.forms import Job
from backend.batch.store import load_batch, status_of, view_batch
from backend.files import write_text
from backend.nightly.settings import NightlyError
from backend.profile.schema import Profile

REPORTS_PATH = Path("data/reports")
_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")
_DETAILS = {
    "notice_period_days": "Notice period",
    "current_ctc_lpa": "Current pay",
    "expected_ctc_lpa": "Expected pay",
    "work_authorization": "Work permission",
    "relocate": "Whether you would relocate",
}
_COLUMNS = {"Result": 18, "Company": 24, "Role": 44, "Why": 60, "Date": 14, "Link": 60}


class Line(BaseModel):
    company: str
    job_id: str
    company_name: str
    title: str
    url: str
    # Why it isn't applied, if so.
    why: str = ""
    at: datetime


class Report(BaseModel):
    made_at: datetime
    # The time of the report before this one, or None for the first.
    since: datetime | None
    applied: list[Line] = []
    not_applied: list[Line] = []
    unsure: list[Line] = []
    # How many failed jobs were tried again, and those that work now.
    tried_again: int = 0
    worked_again: list[Line] = []
    # How many suitable jobs were not in the search before.
    jobs_found: int = 0
    prepared: list[Line] = []
    # In the batch now.
    ready: int = 0
    needs_you: int = 0
    still_preparing: int = 0
    questions: list[str] = []
    missing_details: list[str] = []
    # What went wrong in the run itself.
    problems: list[str] = []

    @property
    def name(self) -> str:
        return f"{self.made_at.astimezone():%Y-%m-%d-%H%M%S}"


class ReportName(BaseModel):
    name: str
    made_at: datetime


class Run(BaseModel):
    """What the run did before its report."""

    retried: list[Job] = []
    added: list[Job] = []
    jobs_found: int = 0
    problems: list[str] = []


def make_report(run: Run, profile: Profile, now: datetime) -> Report:
    earlier = list_reports()
    since = _exact_time(earlier[0]) if earlier else None

    def is_new(moment: datetime | None) -> bool:
        return bool(moment) and (since is None or moment > since)

    applications = load_applications()
    results: dict[str, list[Line]] = {}
    for item in applications.applications:
        if is_new(item.changed_at or item.date):
            results.setdefault(item.status, []).append(_line_of(item))

    batch = load_batch()
    retried = {(job.company, job.id) for job in run.retried}
    added = {(job.company, job.id) for job in run.added}
    failed, worked_again, prepared = [], [], []
    for item in batch.items:
        key = (item.job.company, item.job.id)
        status = status_of(item, applications)
        line = Line(
            company=item.job.company,
            job_id=item.job.id,
            company_name=item.job.company_name,
            title=item.job.title,
            url=item.url,
            why=item.reason,
            at=item.failed_at or item.prepared_at or now,
        )
        if status == "failed" and is_new(item.failed_at):
            failed.append(line)
        elif status in ("ready", "needs_you"):
            if key in retried:
                worked_again.append(line)
            elif key in added:
                prepared.append(line)

    view = view_batch(profile.updated_at)
    statuses = [item.status for item in view.items]
    return Report(
        made_at=now,
        since=since,
        applied=results.get("applied", []),
        not_applied=_one_per_job(results.get("not_submitted", []) + failed),
        unsure=results.get("unsure", []),
        tried_again=len(run.retried),
        worked_again=worked_again,
        jobs_found=run.jobs_found,
        prepared=prepared,
        ready=statuses.count("ready"),
        needs_you=statuses.count("needs_you"),
        still_preparing=statuses.count("waiting") + statuses.count("preparing"),
        questions=[
            shared.question.label for shared in view.questions if not shared.values
        ],
        missing_details=[
            name
            for field, name in _DETAILS.items()
            if getattr(profile.details, field) is None
        ],
        problems=run.problems,
    )


def save_report(report: Report) -> None:
    path = REPORTS_PATH / f"{report.name}.json"
    write_text(path, report.model_dump_json(indent=2) + "\n")


def list_reports() -> list[ReportName]:
    """Return the saved reports, newest first."""
    names = sorted((path.stem for path in REPORTS_PATH.glob("*.json")), reverse=True)
    return [
        ReportName(
            name=name, made_at=datetime.strptime(name, "%Y-%m-%d-%H%M%S").astimezone()
        )
        for name in names
        if _NAME.fullmatch(name)
    ]


def load_report(name: str) -> Report:
    if not _NAME.fullmatch(name):
        raise NightlyError("There is no such report.")
    path = REPORTS_PATH / f"{name}.json"
    try:
        return Report.model_validate_json(path.read_bytes())
    except FileNotFoundError as exc:
        raise NightlyError("There is no such report.") from exc
    except ValidationError as exc:
        raise NightlyError(f"{path} is damaged, so it can't be shown.") from exc


def report_to_excel(report: Report) -> bytes:
    groups = {
        "Applied": report.applied,
        "Not applied": report.not_applied,
        "Not sure": report.unsure,
        "Works now": report.worked_again,
        "Prepared": report.prepared,
    }
    rows = (
        [result, line.company_name, line.title, line.why, line.at, line.url]
        for result, lines in groups.items()
        for line in lines
    )
    return write_table("Report", _COLUMNS, rows)


def summary(report: Report) -> str:
    """Return the report in one line, for a notification."""
    parts = [
        f"{len(report.applied)} applied",
        f"{report.ready} {'form' if report.ready == 1 else 'forms'} ready",
    ]
    if count := len(report.questions):
        parts.append(f"{count} {'question' if count == 1 else 'questions'} for you")
    if report.problems:
        parts.append("something went wrong")
    return ", ".join(parts)


def _exact_time(report: ReportName) -> datetime:
    try:
        return load_report(report.name).made_at
    except NightlyError:
        # Its name has the time without the fraction of a second.
        return report.made_at


def _line_of(item: Application) -> Line:
    is_closed = item.status == "not_submitted"
    return Line(
        company=item.company,
        job_id=item.job_id,
        company_name=item.company_name,
        title=item.title,
        url=item.url,
        why="The form was closed without submitting." if is_closed else "",
        at=(item.changed_at or item.date).astimezone(UTC),
    )


def _one_per_job(lines: list[Line]) -> list[Line]:
    """Keep the latest reason, if a job is in the list twice."""
    latest: dict[tuple[str, str], Line] = {}
    for line in sorted(lines, key=lambda line: line.at):
        latest[line.company, line.job_id] = line
    return list(latest.values())
