"""Keep the list of jobs the user applied for, in data/applications.json."""

import re
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from filelock import FileLock, Timeout
from pydantic import BaseModel, Field

from backend.files import change_file

APPLICATIONS_PATH = Path("data/applications.json")
_WINDOWS_PATH = Path("data/open")

# open: the form's window is open. unsure: NextLeap lost track of the window.
Status = Literal["open", "applied", "not_submitted", "unsure"]
# What the company answered.
Reply = Literal["none", "interview", "offer", "rejected"]
Days = Annotated[int, Field(ge=0, le=365)]


class ApplicationsError(Exception):
    """The list could not be used. The message is safe to show to the user."""


class Application(BaseModel):
    company: str
    job_id: str
    company_name: str
    title: str
    location: str
    url: str
    status: Status = "open"
    # When it was submitted, or when the form was opened if that isn't known.
    date: datetime
    # When the status last changed.
    changed_at: datetime | None = None
    reply: Reply = "none"
    # Stays set if the company rejects the user after an interview.
    interviewed: bool = False
    # The user applied on another site, without NextLeap filling in the form.
    elsewhere: bool = False

    def change(self, status: Status) -> None:
        self.status = status
        self.changed_at = datetime.now(UTC)


class Limits(BaseModel):
    """Days to wait before applying to the same company again."""

    same_role_days: Days = 60
    other_role_days: Days = 30


class Applications(BaseModel):
    limits: Limits = Limits()
    applications: list[Application] = []

    def find(self, company: str, job_id: str) -> Application | None:
        return next(
            (
                item
                for item in self.applications
                if (item.company, item.job_id) == (company, job_id)
            ),
            None,
        )


def load_applications() -> Applications:
    """Return the list, marking forms whose window is gone without a result."""
    with _change_list() as saved:
        for item in saved.applications:
            if item.status == "open" and not is_window_open(item.company, item.job_id):
                item.change("unsure")
    return saved


def add_application(application: Application) -> None:
    """Add a job, replacing an earlier attempt."""
    with _change_list() as saved:
        earlier = saved.find(application.company, application.job_id)
        if earlier:
            saved.applications.remove(earlier)
        saved.applications.append(application)


def confirm_applied(company: str, job_id: str) -> None:
    """Mark a job as applied, because the company confirmed it."""
    with _change_list() as saved:
        if item := saved.find(company, job_id):
            item.change("applied")
            item.date = datetime.now(UTC)


def close_window(company: str, job_id: str, status: Status) -> None:
    """Set the status of a closed form, unless it already has a result."""
    with _change_list() as saved:
        item = saved.find(company, job_id)
        if item and item.status == "open":
            item.change(status)


def set_status(company: str, job_id: str, status: Status) -> None:
    """Set the status the user chose."""
    with _change_list() as saved:
        item = saved.find(company, job_id)
        if item is None:
            raise ApplicationsError("This job isn't in your list. Reload the page.")
        item.change(status)


def set_reply(company: str, job_id: str, reply: Reply) -> None:
    """Set what the company answered, which only the user knows."""
    with _change_list() as saved:
        item = saved.find(company, job_id)
        if item is None or item.status != "applied":
            raise ApplicationsError(
                "This job isn't in your list as applied. Reload the page."
            )
        item.reply = reply
        if reply != "rejected":
            item.interviewed = reply != "none"


def set_limits(limits: Limits) -> None:
    with _change_list() as saved:
        saved.limits = limits


@contextmanager
def hold_window(company: str, job_id: str) -> Iterator[None]:
    """Show that a job's form is open. Ends by itself if this process stops."""
    try:
        with _window_lock(company, job_id).acquire(timeout=2):
            yield
    except Timeout as exc:
        raise ApplicationsError(
            "This form is already open in another Edge window."
        ) from exc


def is_window_open(company: str, job_id: str) -> bool:
    try:
        with _window_lock(company, job_id).acquire(timeout=0):
            return False
    except Timeout:
        return True


def _window_lock(company: str, job_id: str) -> FileLock:
    _WINDOWS_PATH.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w-]", "_", f"{company}-{job_id}")
    return FileLock(_WINDOWS_PATH / f"{name}.lock")


def _change_list() -> AbstractContextManager[Applications]:
    return change_file(APPLICATIONS_PATH, Applications, ApplicationsError)
