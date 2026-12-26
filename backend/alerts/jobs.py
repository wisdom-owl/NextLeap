"""Keep the jobs from alert emails, which the user applies for on the job site."""

import hashlib
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, computed_field

from backend.applications.repeat import RepeatError, check_company, check_same_job
from backend.applications.store import Application, Applications, add_application
from backend.files import change_file
from backend.jobs.match import (
    asks_too_much,
    is_in_place,
    title_mismatch,
    wishes_of,
    years_asked,
)
from backend.jobs.search import FoundJob
from backend.profile.experience import months_worked
from backend.profile.schema import Profile
from backend.profile.words import plain_words

ALERT_JOBS_PATH = Path("data/alert_jobs.json")
# An alert doesn't say when a job closes.
_KEEP = timedelta(days=30)
# "Acme" and "Acme India Pvt. Ltd." are the same company.
_NOT_THE_NAME = {"private", "pvt", "limited", "ltd", "llp", "llc", "inc", "india"}


class AlertJobsError(Exception):
    """The jobs could not be used. The message is safe to show to the user."""


class AlertJob(BaseModel):
    source: Literal["Naukri", "LinkedIn"]
    title: str
    company_name: str
    # Empty if the alert doesn't say.
    location: str = ""
    experience: str = ""
    # The page shows it as a link, and an email can contain anything.
    url: Annotated[str, Field(pattern=r"^https://")]
    received_at: datetime

    @computed_field
    def id(self) -> str:
        """The same for a job that arrives in several alerts, or from both sites."""
        text = f"{self.company}/{plain_words(self.title)}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    @property
    def company(self) -> str:
        return _company_key(self.company_name)


class AlertJobs(BaseModel):
    jobs: list[AlertJob] = []
    # The ids of jobs the user doesn't want to see.
    hidden: list[str] = []


class ListedAlertJob(AlertJob):
    # Set if the user applied to this company recently.
    wait: str = ""


def add_alert_jobs(jobs: list[AlertJob]) -> None:
    """Add the jobs of new alerts, and forget the old ones."""
    oldest = datetime.now(UTC) - _KEEP
    with _change_jobs() as saved:
        # The latest alert wins, as it shows that the job is still open.
        by_time = sorted([*saved.jobs, *jobs], key=lambda job: job.received_at)
        known = {job.id: job for job in by_time}
        saved.jobs = [job for job in known.values() if job.received_at >= oldest]


def load_alert_jobs() -> AlertJobs:
    with _change_jobs() as saved:
        return saved


def list_alert_jobs(
    saved: AlertJobs,
    found: list[FoundJob],
    applications: Applications,
    profile: Profile,
) -> list[ListedAlertJob]:
    """Return the jobs that suit the user, newest first.

    Leaves out those also in `found`, as NextLeap can fill in the form of these.
    """
    wishes = wishes_of(profile, months_worked(profile.resume.experience, date.today()))
    fillable = {
        (_company_key(job.company_name), plain_words(job.title)) for job in found
    }
    listed = []
    for job in saved.jobs:
        years = years_asked(f"{job.experience} of experience")
        if (
            job.id in saved.hidden
            or (job.company, plain_words(job.title)) in fillable
            or title_mismatch(job.title, wishes)
            or (job.location and not is_in_place(job.location, wishes))
            or (years and asks_too_much(years[0], wishes))
        ):
            continue
        wait = ""
        try:
            check_same_job(applications, job.company, job.id)
            check_company(
                applications,
                job.company,
                job.company_name,
                job.title,
                profile.search.roles,
                date.today(),
            )
        except RepeatError as exc:
            if not exc.can_continue:
                continue
            wait = str(exc)
        listed.append(ListedAlertJob(**job.model_dump(exclude={"id"}), wait=wait))
    return sorted(listed, key=lambda job: job.received_at, reverse=True)


def hide_alert_job(id: str) -> None:
    with _change_jobs() as saved:
        if id not in saved.hidden:
            saved.hidden.append(id)


def show_hidden_alert_jobs() -> None:
    with _change_jobs() as saved:
        saved.hidden = []


def record_applied(id: str) -> None:
    """Add a job to the applications, because the user says they applied."""
    job = next((job for job in load_alert_jobs().jobs if job.id == id), None)
    if job is None:
        raise AlertJobsError("This job isn't in your list anymore. Reload the page.")
    now = datetime.now(UTC)
    add_application(
        Application(
            company=job.company,
            job_id=job.id,
            company_name=job.company_name,
            title=job.title,
            location=job.location,
            url=job.url,
            status="applied",
            date=now,
            changed_at=now,
        )
    )


def _company_key(name: str) -> str:
    words = plain_words(name).split()
    return "-".join([w for w in words if w not in _NOT_THE_NAME] or words)


def _change_jobs() -> AbstractContextManager[AlertJobs]:
    return change_file(ALERT_JOBS_PATH, AlertJobs, AlertJobsError)
