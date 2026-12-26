"""Find jobs that suit the user at the companies NextLeap knows."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import BaseModel

from backend.applications.repeat import RepeatError, check_company, check_same_job
from backend.applications.store import Applications
from backend.apply.greenhouse import (
    ApplyError,
    Posting,
    find_job,
    list_jobs,
    read_description,
)
from backend.files import change_file
from backend.jobs.match import (
    Reason,
    Wishes,
    asks_too_much,
    is_in_place,
    matching_skills,
    title_mismatch,
    wishes_of,
    years_asked,
)
from backend.profile.experience import months_worked
from backend.profile.schema import Profile

JOBS_PATH = Path("data/jobs.json")
_STARTING_COMPANIES = Path(__file__).with_name("companies.json")
# Quick enough, without putting a load on Greenhouse.
_REQUESTS_AT_ONCE = 8


class JobsError(Exception):
    """Jobs could not be searched. The message is safe to show to the user."""


class Company(BaseModel):
    # The company's name in Greenhouse links.
    id: str
    name: str


class CompanyMatch(BaseModel):
    """What was found for a company name the user typed."""

    query: str
    company: Company | None = None
    jobs: int = 0
    jobs_in_place: int = 0
    already_added: bool = False


class FoundJob(Posting):
    # Why it was left out, or None if it suits the user.
    left_out: Reason | None = None
    # As the job says it, such as "3-5 years". Empty if it doesn't say.
    experience: str = ""
    skills: list[str] = []


class Search(BaseModel):
    """The last search, and what the user wants kept for the next ones."""

    searched_at: datetime | None = None
    unreachable: list[str] = []
    jobs: list[FoundJob] = []
    # "company/job id"
    hidden: list[str] = []
    added: list[Company] = []


class ListedJob(FoundJob):
    # Set if the user applied to this company recently.
    wait: str = ""


def find_jobs(profile: Profile) -> None:
    """Search every company, and save the jobs in the right place."""
    wishes = wishes_of(profile, months_worked(profile.resume.experience, date.today()))
    if not wishes.roles:
        raise JobsError(
            "NextLeap doesn't know which jobs to look for yet. Choose Suggest roles on "
            "the Profile page, or add a role there."
        )
    companies = all_companies(load_search())
    with ThreadPoolExecutor(_REQUESTS_AT_ONCE) as pool:
        lists = list(pool.map(_try_list_jobs, companies))
        unreachable = [
            company.name
            for company, jobs in zip(companies, lists, strict=True)
            if jobs is None
        ]
        if len(unreachable) == len(companies):
            raise JobsError(
                "Could not reach Greenhouse. Check your internet connection and try "
                "again."
            )
        in_place = [
            posting
            for jobs in lists
            for posting in jobs or []
            if is_in_place(posting.location, wishes)
        ]
        found = list(pool.map(lambda posting: _judge(posting, wishes), in_place))
    with _change_search() as saved:
        saved.searched_at = datetime.now(UTC)
        saved.unreachable = unreachable
        saved.jobs = [job for job in found if job]


def load_search() -> Search:
    with _change_search() as saved:
        return saved


def list_found(
    search: Search, applications: Applications, profile: Profile
) -> list[ListedJob]:
    """Return the jobs still to consider, best first."""
    listed = []
    for job in search.jobs:
        if f"{job.company}/{job.id}" in search.hidden:
            continue
        try:
            check_same_job(applications, job.company, job.id)
        except RepeatError:
            continue
        wait = ""
        try:
            check_company(
                applications,
                job.company,
                job.company_name,
                job.title,
                profile.search.roles,
                date.today(),
            )
        except RepeatError as exc:
            wait = str(exc)
        listed.append(ListedJob(**job.model_dump(), wait=wait))
    return sorted(listed, key=lambda job: (-len(job.skills), -job.posted.timestamp()))


def hide_job(company: str, job_id: str) -> None:
    with _change_search() as saved:
        key = f"{company}/{job_id}"
        if key not in saved.hidden:
            saved.hidden.append(key)


def show_hidden() -> None:
    with _change_search() as saved:
        saved.hidden = []


def look_up_companies(names: list[str], profile: Profile) -> list[CompanyMatch]:
    """Find each company by its name or a job link, for the user to confirm."""
    wishes = wishes_of(profile, None)
    known = {company.id for company in all_companies(load_search())}
    with ThreadPoolExecutor(_REQUESTS_AT_ONCE) as pool:
        return list(pool.map(lambda name: _look_up(name, wishes, known), names))


def add_companies(companies: list[Company]) -> None:
    with _change_search() as saved:
        known = {company.id for company in all_companies(saved)}
        saved.added += [company for company in companies if company.id not in known]


def all_companies(search: Search) -> list[Company]:
    starting = json.loads(_STARTING_COMPANIES.read_text(encoding="utf-8"))
    return [Company(id=id, name=name) for id, name in starting.items()] + search.added


def _change_search() -> AbstractContextManager[Search]:
    return change_file(JOBS_PATH, Search, JobsError)


def _try_list_jobs(company: Company) -> list[Posting] | None:
    try:
        return list_jobs(company.id)
    except ApplyError:
        return None


def _judge(posting: Posting, wishes: Wishes) -> FoundJob | None:
    """Say whether a job suits the user, or return None if it has just closed."""
    found = FoundJob(**posting.model_dump())
    found.left_out = title_mismatch(posting.title, wishes)
    if found.left_out:
        return found
    try:
        description = read_description(posting.company, posting.id)
    except ApplyError:
        return None
    found.skills = matching_skills(description, wishes)
    if asked := years_asked(description):
        years, found.experience = asked
        if asks_too_much(years, wishes):
            found.left_out = "experience"
    return found


def _look_up(name: str, wishes: Wishes, known: set[str]) -> CompanyMatch:
    for id in _possible_ids(name):
        try:
            jobs = list_jobs(id)
        except ApplyError:
            continue
        if not jobs:
            continue
        return CompanyMatch(
            query=name,
            company=Company(id=id, name=jobs[0].company_name),
            jobs=len(jobs),
            jobs_in_place=sum(is_in_place(job.location, wishes) for job in jobs),
            already_added=id in known,
        )
    return CompanyMatch(query=name)


def _possible_ids(name: str) -> list[str]:
    if "/" in name:
        try:
            return [find_job(name)[0]]
        except ApplyError:
            return []
    words = re.findall(r"[a-z0-9]+", name.casefold())
    return list(dict.fromkeys(["".join(words), "-".join(words)])) if words else []
