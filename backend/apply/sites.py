"""Pick the application system a job is on. The rest of the app needs only this."""

from typing import Literal, Protocol
from urllib.parse import SplitResult, urlsplit

from playwright.sync_api import FilePayload, Page, Request, Response

from backend.apply import ashby, greenhouse, lever
from backend.apply.forms import Form, Posting, Question, SiteName


class Site(Protocol):
    """What each system's module offers."""

    def find_job(self, link: str) -> tuple[str, str]:
        """Return the company and job id behind a link."""

    def job_url(self, company: str, job_id: str) -> str: ...
    def form_url(self, company: str, job_id: str) -> str: ...
    def list_jobs(self, company: str) -> list[Posting]: ...
    def read_company_name(self, company: str) -> str: ...
    def read_description(self, company: str, job_id: str) -> str: ...
    def read_form(self, company: str, job_id: str) -> Form: ...

    def wait_until_ready(self, page: Page) -> None:
        """Wait for the form's scripts. Answers filled in earlier would be lost."""

    def fill_question(self, page: Page, question: Question, values: list[str]) -> None:
        """Fill one question, or raise NotFilledError."""

    def attach(self, page: Page, question: Question, file: FilePayload) -> None:
        """Attach the resume, or raise NotFilledError."""

    def is_submission(self, request: Request, job_id: str) -> bool: ...

    def outcome(self, response: Response) -> Literal["applied", "refused", "unknown"]:
        """Say what the reply to a submission means."""

    def is_confirmation(self, address: SplitResult, job_id: str) -> bool:
        """Say whether a page is shown only after applying to this job."""


SITES: dict[SiteName, Site] = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
}


def find_job(link: str) -> tuple[SiteName, str, str]:
    """Return the system, company and job id behind a job link."""
    host = urlsplit(link.strip()).hostname
    name: SiteName = {lever.HOST: "lever", ashby.HOST: "ashby"}.get(host, "greenhouse")
    return name, *SITES[name].find_job(link)
