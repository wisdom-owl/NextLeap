"""Find jobs that suit the user at the companies NextLeap knows."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, computed_field

from backend.applications.repeat import RepeatError, check_company, check_same_job
from backend.applications.store import Applications
from backend.apply.forms import ApplyError, Posting, SiteName
from backend.apply.sites import SITES, find_job
from backend.files import change_file
from backend.jobs.match import (
    Reason,
    Wishes,
    asks_too_much,
    is_in_place,
    matching_skills,
    places_of,
    title_mismatch,
    wishes_of,
    years_asked,
)
from backend.profile.experience import is_current, months_worked
from backend.profile.schema import Profile
from backend.profile.words import company_key

JOBS_PATH = Path("data/jobs.json")
STARTING_COMPANIES = Path(__file__).with_name("companies.json")
# Quick enough, without putting a load on the systems.
_REQUESTS_AT_ONCE = 8
_MONTH = timedelta(days=30)


class JobsError(Exception):
    """Jobs could not be searched. The message is safe to show to the user."""


class Company(BaseModel):
    site: SiteName = "greenhouse"
    # The company's name in the system's links.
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
    # Names of companies whose jobs the user doesn't want to see.
    hidden_companies: list[str] = []
    # Current employers whose jobs the user does want to see.
    shown_employers: list[str] = []
    added: list[Company] = []


class HiddenCompany(BaseModel):
    name: str
    # Hidden by NextLeap, because the user works there.
    is_employer: bool


class ListedJob(FoundJob):
    # The preferred locations that it is in.
    places: list[str] = []
    # Set if the user applied to this company recently.
    wait: str = ""

    @computed_field
    def url(self) -> str:
        return SITES[self.site].job_url(self.company, self.id)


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
        lists = list(pool.map(lambda c: _try_list_jobs(c, wishes), companies))
        unreachable = [
            company.name
            for company, jobs in zip(companies, lists, strict=True)
            if jobs is None
        ]
        if len(unreachable) == len(companies):
            raise JobsError(
                "Could not reach any job list. Check your internet connection and "
                "try again."
            )
        in_place = [posting for jobs in lists for posting in jobs or []]
        found = list(pool.map(lambda posting: _judge(posting, wishes), in_place))
    with change_search() as saved:
        saved.searched_at = datetime.now(UTC)
        saved.unreachable = unreachable
        saved.jobs = [job for job in found if job]


def load_search() -> Search:
    with change_search() as saved:
        return saved


def list_found(
    search: Search, applications: Applications, profile: Profile
) -> list[ListedJob]:
    """Return the jobs still to consider, best first."""
    wishes = wishes_of(profile, months=None)
    hidden = hidden_keys(search, profile)
    listed = []
    for job in search.jobs:
        if (
            f"{job.company}/{job.id}" in search.hidden
            or company_key(job.company_name) in hidden
        ):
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
        places = places_of(job.location, wishes)
        listed.append(ListedJob(**job.model_dump(), wait=wait, places=places))
    return sorted(listed, key=lambda j: rank(j.posted, j.skills, j.places, wishes))


def rank(
    posted: datetime, skills: list[str], places: list[str], wishes: Wishes
) -> tuple[bool, float]:
    """Return a key to sort jobs by, lowest for the best one.

    Those in the first preferred location come before all others. An old posting may be
    filled already, so each month costs one matching skill.
    """
    is_elsewhere = bool(wishes.places) and wishes.places[0] not in places
    return is_elsewhere, (datetime.now(UTC) - posted) / _MONTH - len(skills)


def hide_job(company: str, job_id: str) -> None:
    with change_search() as saved:
        key = f"{company}/{job_id}"
        if key not in saved.hidden:
            saved.hidden.append(key)


def show_hidden() -> None:
    with change_search() as saved:
        saved.hidden = []


def list_hidden_companies(search: Search, profile: Profile) -> list[HiddenCompany]:
    """Return the companies to leave out: the user's employer, and their choices."""
    shown = {company_key(name) for name in search.shown_employers}
    found = {}
    for job in profile.resume.experience:
        key = company_key(job.company)
        if is_current(job) and key and key not in shown:
            found[key] = HiddenCompany(name=job.company, is_employer=True)
    for name in search.hidden_companies:
        found.setdefault(company_key(name), HiddenCompany(name=name, is_employer=False))
    return list(found.values())


def hidden_keys(search: Search, profile: Profile) -> set[str]:
    return {company_key(item.name) for item in list_hidden_companies(search, profile)}


def hide_company(name: str) -> None:
    with change_search() as saved:
        _forget(saved, name)
        saved.hidden_companies.append(name)


def show_company(name: str, profile: Profile) -> None:
    """Show a company's jobs again, even if the user works there."""
    with change_search() as saved:
        _forget(saved, name)
        if company_key(name) in hidden_keys(saved, profile):
            saved.shown_employers.append(name)


def look_up_companies(names: list[str], profile: Profile) -> list[CompanyMatch]:
    """Find each company by its name or a job link, for the user to confirm.

    A name can be found on several systems, or be another company there.
    """
    wishes = wishes_of(profile, None)
    known = {_key(company) for company in all_companies(load_search())}
    with ThreadPoolExecutor(_REQUESTS_AT_ONCE) as pool:
        found = pool.map(lambda name: _look_up(name, wishes, known), names)
        return [match for matches in found for match in matches]


def add_companies(companies: list[Company]) -> None:
    with change_search() as saved:
        known = {_key(company) for company in all_companies(saved)}
        saved.added += [item for item in companies if _key(item) not in known]


def all_companies(search: Search) -> list[Company]:
    return starting_companies() + search.added


def starting_companies() -> list[Company]:
    starting = json.loads(STARTING_COMPANIES.read_text(encoding="utf-8"))
    return [
        Company(site=site, id=id, name=name)
        for site, companies in starting.items()
        for id, name in companies.items()
    ]


def change_search() -> AbstractContextManager[Search]:
    return change_file(JOBS_PATH, Search, JobsError)


def _forget(search: Search, name: str) -> None:
    """Undo what the user chose for a company before."""
    key = company_key(name)
    for names in (search.hidden_companies, search.shown_employers):
        names[:] = [other for other in names if company_key(other) != key]


def _try_list_jobs(company: Company, wishes: Wishes) -> list[Posting] | None:
    """Return a company's jobs in the right place, or None if they can't be read."""
    try:
        jobs = SITES[company.site].list_jobs(company.id)
    # One company's odd list must not stop the search of all the others.
    except (ApplyError, KeyError, TypeError, ValueError):
        return None
    # At once, as the other jobs' descriptions would fill the memory.
    jobs = [job for job in jobs if is_in_place(job.location, wishes)]
    for job in jobs:
        job.company_name = job.company_name or company.name
    return jobs


def _judge(posting: Posting, wishes: Wishes) -> FoundJob | None:
    """Say whether a job suits the user, or return None if it has just closed."""
    found = FoundJob(**posting.model_dump())
    found.left_out = title_mismatch(posting.title, wishes)
    if found.left_out:
        return found
    description = posting.description
    try:
        if not description:
            site = SITES[posting.site]
            description = site.read_description(posting.company, posting.id)
    except ApplyError:
        return None
    found.skills = matching_skills(description, wishes)
    if asked := years_asked(description):
        years, found.experience = asked
        if asks_too_much(years, wishes):
            found.left_out = "experience"
    return found


def _key(company: Company) -> tuple[SiteName, str]:
    return company.site, company.id


def _look_up(
    name: str, wishes: Wishes, known: set[tuple[SiteName, str]]
) -> list[CompanyMatch]:
    matches = []
    for site, ids in _possible_ids(name).items():
        for id in ids:
            try:
                jobs = SITES[site].list_jobs(id)
            except ApplyError:
                continue
            if not jobs:
                continue
            full_name = jobs[0].company_name or SITES[site].read_company_name(id)
            matches.append(
                CompanyMatch(
                    query=name,
                    company=Company(site=site, id=id, name=full_name),
                    jobs=len(jobs),
                    jobs_in_place=sum(is_in_place(j.location, wishes) for j in jobs),
                    already_added=(site, id) in known,
                )
            )
            break
    return matches or [CompanyMatch(query=name)]


def _possible_ids(name: str) -> dict[SiteName, list[str]]:
    if "/" in name:
        try:
            site, company, _ = find_job(name)
        except ApplyError:
            return {}
        return {site: [company]}
    words = re.findall(r"[a-z0-9]+", name.casefold())
    ids = list(dict.fromkeys(["".join(words), "-".join(words)])) if words else []
    return dict.fromkeys(SITES, ids)
