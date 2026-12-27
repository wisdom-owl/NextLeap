"""Keep the jobs that NextLeap can only link to, as the user applies on the job site."""

import hashlib
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, computed_field

from backend.applications.repeat import RepeatError, check_company, check_same_job
from backend.applications.store import Application, Applications, add_application
from backend.files import change_file
from backend.jobs.match import (
    Wishes,
    asks_too_much,
    is_in_place,
    places_of,
    title_mismatch,
    wishes_of,
    years_asked,
)
from backend.jobs.search import Search, hidden_keys, rank
from backend.profile.experience import months_worked
from backend.profile.schema import Profile
from backend.profile.words import company_key, plain_words

LINKS_PATH = Path("data/link_jobs.json")
# An alert doesn't say when a job closes.
_KEEP = timedelta(days=30)


class LinksError(Exception):
    """The jobs could not be used. The message is safe to show to the user."""


class LinkJob(BaseModel):
    # The site the job is on, such as "Naukri".
    source: str
    title: str
    company_name: str
    # Empty if it isn't known.
    location: str = ""
    experience: str = ""
    skills: list[str] = []
    # The page shows it as a link, and it comes from outside.
    url: Annotated[str, Field(pattern=r"^https://")]
    # For a job from an alert, when the alert arrived.
    posted: AwareDatetime

    @computed_field
    def id(self) -> str:
        """The same for a job that arrives several times, or from several sites."""
        text = f"{self.company}/{plain_words(self.title)}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    @property
    def company(self) -> str:
        return company_key(self.company_name)


class Links(BaseModel):
    # From alert emails, collected over time.
    alerts: list[LinkJob] = []
    # From the last search, which leaves out the jobs that have closed.
    searched: list[LinkJob] = []
    # Why the last search failed, or empty.
    problem: str = ""
    # Why the last look at the alert emails failed, or empty.
    alerts_problem: str = ""
    # The ids of jobs the user doesn't want to see.
    hidden: list[str] = []

    def jobs(self) -> list[LinkJob]:
        """Return each job once."""
        return list({job.id: job for job in [*self.alerts, *self.searched]}.values())


class ListedLink(LinkJob):
    # The preferred locations that it is in.
    places: list[str] = []
    # Set if the user applied to this company recently.
    wait: str = ""


def add_alert_jobs(jobs: list[LinkJob]) -> None:
    """Add the jobs of new alerts, and forget the old ones."""
    oldest = datetime.now(UTC) - _KEEP
    with change_links() as saved:
        # The latest alert wins, as it shows that the job is still open.
        by_time = sorted([*saved.alerts, *jobs], key=lambda job: job.posted)
        known = {job.id: job for job in by_time}
        saved.alerts = [job for job in known.values() if job.posted >= oldest]


def load_links() -> Links:
    with change_links() as saved:
        return saved


def suits(job: LinkJob, wishes: Wishes) -> bool:
    years = years_asked(f"{job.experience} of experience")
    return not (
        title_mismatch(job.title, wishes)
        or (job.location and not is_in_place(job.location, wishes))
        or (years and asks_too_much(years[0], wishes))
    )


def list_links(
    saved: Links,
    search: Search,
    applications: Applications,
    profile: Profile,
) -> list[ListedLink]:
    """Return the jobs that suit the user, best first.

    Leaves out those also in `search`, as NextLeap can fill in the form of these.
    """
    wishes = wishes_of(profile, months_worked(profile.resume.experience, date.today()))
    fillable = {
        (company_key(job.company_name), plain_words(job.title)) for job in search.jobs
    }
    hidden = hidden_keys(search, profile)
    listed = []
    for job in saved.jobs():
        if (
            job.id in saved.hidden
            or job.company in hidden
            or (job.company, plain_words(job.title)) in fillable
            or not suits(job, wishes)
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
        places = places_of(job.location, wishes)
        listed.append(
            ListedLink(**job.model_dump(exclude={"id"}), wait=wait, places=places)
        )
    return sorted(listed, key=lambda j: rank(j.posted, j.skills, j.places, wishes))


def hide_link(id: str) -> None:
    with change_links() as saved:
        if id not in saved.hidden:
            saved.hidden.append(id)


def show_hidden_links() -> None:
    with change_links() as saved:
        saved.hidden = []


def record_applied(id: str) -> None:
    """Add a job to the applications, because the user says they applied."""
    job = next((job for job in load_links().jobs() if job.id == id), None)
    if job is None:
        raise LinksError("This job isn't in your list anymore. Reload the page.")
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
            elsewhere=True,
        )
    )


def change_links() -> AbstractContextManager[Links]:
    return change_file(LINKS_PATH, Links, LinksError)
