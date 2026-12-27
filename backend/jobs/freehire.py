"""Search freehire.me, which collects jobs from many job sites and company pages.

Its public API is free without an account for a person's own job search, see
https://freehire.me/docs/api.md. It gets the job titles and the country, and nothing
else about the user.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

from pydantic import ValidationError

from backend.apply import web
from backend.apply.forms import ApplyError
from backend.jobs.links import LinkJob, change_links, suits
from backend.jobs.match import Wishes, matching_skills, wishes_of, years_asked
from backend.profile.experience import months_worked
from backend.profile.schema import Profile
from backend.profile.words import plain_words

_API = "https://freehire.me/api/v1/agent/jobs/search"
_JOB_PAGE = "https://freehire.me/jobs/"
_COUNTRY_CODES = {"India": "in"}
_DAYS = 7
# The most that the API allows.
_TITLES_AT_ONCE = 5
_PAGE_SIZE = 100
# Far more than a week of jobs for five usual titles.
_MOST_PAGES = 50
_REQUESTS_AT_ONCE = 4
# The source types that lead to the employer's own page.
_EMPLOYER_PAGES = {"ats", "company"}
_SITE_NAMES = {"linkedin": "LinkedIn", "smartrecruiters": "SmartRecruiters"}


class FreehireError(Exception):
    """freehire.me could not be searched. The message is safe to show to the user."""


def find_links(profile: Profile) -> str:
    """Search and save the jobs that suit the user. Returns the problem, if any.

    After a problem the jobs of the last search stay, so the user still has those.
    """
    wishes = wishes_of(profile, months_worked(profile.resume.experience, date.today()))
    titles = [
        title
        for role in profile.search.roles
        for name in (role.title, *role.similar_titles)
        if (title := plain_words(name))
    ]
    jobs, problem = [], ""
    try:
        jobs = _search(list(dict.fromkeys(titles)), wishes)
    except FreehireError as exc:
        problem = str(exc)
    with change_links() as saved:
        saved.problem = problem
        if not problem:
            saved.searched = jobs
    return problem


def _search(titles: list[str], wishes: Wishes) -> list[LinkJob]:
    country = _COUNTRY_CODES.get(wishes.country)
    if country is None:
        raise FreehireError("NextLeap can search freehire.me only for jobs in India.")
    groups = [
        titles[start : start + _TITLES_AT_ONCE]
        for start in range(0, len(titles), _TITLES_AT_ONCE)
    ]
    try:
        with ThreadPoolExecutor(_REQUESTS_AT_ONCE) as pool:
            rows = [row for group in groups for row in _read(group, country, pool)]
            # The employer's own page and newer jobs come last, for the choice below.
            rows.sort(
                key=lambda row: (
                    row.get("source_type") in _EMPLOYER_PAGES,
                    str(row.get("posted_at")),
                )
            )
            jobs = _to_links(rows, wishes)
    except ApplyError as exc:
        raise FreehireError(
            "Could not search freehire.me, so the link-only jobs weren't updated. "
            "Try again later."
        ) from exc
    # Its answer changed, or isn't an answer at all.
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise FreehireError(
            "NextLeap could not understand the answer of freehire.me, so the link-only "
            "jobs weren't updated."
        ) from exc
    suited = [job for job in jobs if job and suits(job, wishes)]
    # A big company can have hundreds of openings with one title. The last one stays.
    suited.sort(key=lambda job: len(job.skills))
    return list({job.id: job for job in suited}.values())


def _read(titles: list[str], country: str, pool: ThreadPoolExecutor) -> list[dict]:
    """Return every recent job with one of the titles."""

    def read_page(page: int) -> dict:
        response = web.get(
            _API,
            q=" OR ".join(f'title:"{title}"' for title in titles),
            countries=country,
            posted_within_days=str(_DAYS),
            # Posts in chat groups, which are less reliable.
            source_type_exclude="social",
            description_format="text",
            sort="posted_at",
            limit=str(_PAGE_SIZE),
            offset=str(page * _PAGE_SIZE),
        )
        if response.status_code != 200:
            raise ApplyError(f"freehire.me answered {response.status_code}.")
        answer = response.json()
        # Without a filter, the answer would hold the jobs of the whole world.
        if ignored := answer["meta"].get("ignored_params"):
            raise ValueError(f"Ignored: {ignored}")
        return answer

    first = read_page(0)
    pages = min(-(-first["meta"]["total"] // _PAGE_SIZE), _MOST_PAGES)
    rest = pool.map(read_page, range(1, pages))
    return [row for page in (first, *rest) for row in page["data"]]


def _to_links(rows: list[dict], wishes: Wishes) -> list[LinkJob | None]:
    """Return the jobs, without the odd one that can't be read."""
    jobs = []
    problem = None
    for row in rows:
        try:
            jobs.append(_to_link(row, wishes))
        except (AttributeError, KeyError, TypeError) as exc:
            problem = exc
    if problem and not jobs:
        raise ValueError("No job could be read.") from problem
    return jobs


def _to_link(row: dict, wishes: Wishes) -> LinkJob | None:
    """Return the job, or None if it lacks something the list needs."""
    description = row.get("description") or ""
    location = row.get("location") or ", ".join(row.get("cities") or [])
    if row.get("work_mode") == "remote" and "remote" not in location.casefold():
        location = f"Remote, {location or wishes.country}"
    if asked := years_asked(f"{row['title']}\n{description}"):
        experience = asked[1]
    else:
        years = (row.get("enrichment") or {}).get("experience_years_min")
        experience = f"{years}+ years" if years else ""
    source = row["source"]
    url = row.get("apply_url") or row.get("url") or _JOB_PAGE + row["public_slug"]
    try:
        return LinkJob(
            source=_SITE_NAMES.get(source, source.capitalize()),
            title=row["title"],
            company_name=row["company"],
            location=location or wishes.country,
            experience=experience,
            skills=matching_skills(description, wishes),
            url=url,
            posted=row["posted_at"],
        )
    except ValidationError:
        return None
