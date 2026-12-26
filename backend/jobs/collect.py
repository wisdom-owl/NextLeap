"""Find companies on the career-ops list that started hiring in India, and add them.

Usage: python -m backend.jobs.collect

The nightly run does this once a week. It only reads public job lists. If it is
interrupted, the next time goes on where it stopped.
"""

import json
import re
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import httpx
from pydantic import BaseModel

from backend.apply.forms import ApplyError, TemporaryError
from backend.apply.sites import SITES
from backend.apply.web import get
from backend.jobs.match import Wishes, is_in_place
from backend.jobs.search import (
    Company,
    JobsError,
    add_companies,
    all_companies,
    load_search,
)

PROGRESS_PATH = Path("data/collect.ndjson")
# When the companies that come with NextLeap were collected.
_STARTING_LIST_MADE = date(2026, 12, 26)
_FILES_URL = (
    "https://api.github.com/repos/career-ops-hq/career-ops/contents/employers/boards"
)
_FILE_HOST = "https://raw.githubusercontent.com/"
# For each system. Slow on purpose, as this reads thousands of lists.
_REQUESTS_AT_ONCE = 4
_ROUNDS = 3
# With more than this share out of reach, something is wrong on this side.
_MOST_UNREACHABLE = 0.1
_INDIA = Wishes(roles=[], country="India", places=[], months=None, skills=[])


class CollectError(Exception):
    """The companies could not be collected. The message is safe to show."""


class Checked(BaseModel):
    """A company whose job list was read."""

    company: Company
    hires_in_india: bool


def is_collecting_due(last: date | None, today: date) -> bool:
    """Say whether a Monday has come since the companies were last collected."""
    monday = today - timedelta(days=today.weekday())
    return (last or _STARTING_LIST_MADE) < monday


def collect_companies(progress: Path = PROGRESS_PATH) -> int:
    """Add the companies that hire in India now. Returns how many are new."""
    companies = _download_list()
    checked = _load_progress(progress)
    known = {_key(company) for company in all_companies(load_search())}
    progress.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(_ROUNDS):
        done = known | {_key(item.company) for item in checked}
        left = [company for company in companies if _key(company) not in done]
        if not left:
            break
        with progress.open("a", encoding="utf-8") as file:
            for item in _check_all(left):
                checked.append(item)
                file.write(item.model_dump_json() + "\n")
                file.flush()
    done = known | {_key(item.company) for item in checked}
    missed = sum(_key(company) not in done for company in companies)
    if missed > len(companies) * _MOST_UNREACHABLE:
        raise CollectError(
            f"{missed} companies could not be reached. The next run goes on from there."
        )
    new = [
        item.company
        for item in checked
        if item.hires_in_india and _key(item.company) not in known
    ]
    add_companies(new)
    # The next time, every company is checked again.
    progress.unlink(missing_ok=True)
    return len(new)


def _download_list() -> list[Company]:
    """Return the companies on the career-ops list that NextLeap can read."""
    companies = {}
    try:
        for site in SITES:
            for entry in _read(f"{_FILES_URL}/{site}").json():
                url = entry["download_url"] or ""
                if not url.startswith(_FILE_HOST) or not url.endswith(".ndjson"):
                    continue
                for line in _read(url).text.splitlines():
                    row = json.loads(line)
                    id = row["board"]
                    # European boards have separate addresses, which NextLeap doesn't
                    # use. The id becomes part of an address, so it must stay one part.
                    if row.get("region") == "eu" or re.search(r"[/\\?#]|\.\.", id):
                        continue
                    company = Company(site=site, id=id, name=row.get("name") or id)
                    companies[_key(company)] = company
    except TemporaryError as exc:
        raise CollectError(str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise CollectError("The career-ops company list can't be read now.") from exc
    if not companies:
        raise CollectError("The career-ops company list is empty.")
    return list(companies.values())


def _read(url: str) -> httpx.Response:
    response = get(url)
    if response.status_code != 200:
        raise CollectError(
            "The career-ops company list could not be downloaded "
            f"(error {response.status_code})."
        )
    return response


def _key(company: Company) -> tuple[str, str]:
    # The same company can be listed as "Acme" and "acme".
    return company.site, company.id.casefold()


def _check_all(companies: list[Company]) -> Iterator[Checked]:
    """Check the companies, leaving out those that can't be reached.

    Each system has its own queue, so a slow one delays no other.
    """
    pools = {site: ThreadPoolExecutor(_REQUESTS_AT_ONCE) for site in SITES}
    try:
        checks = [pools[company.site].submit(_check, company) for company in companies]
        for check in as_completed(checks):
            if item := check.result():
                yield item
    finally:
        for pool in pools.values():
            pool.shutdown(cancel_futures=True)


def _check(company: Company) -> Checked | None:
    try:
        jobs = SITES[company.site].list_jobs(company.id)
    except TemporaryError:
        return None
    # The company closed its list, or it has an odd one that a search can't use.
    except (ApplyError, KeyError, TypeError, ValueError):
        jobs = []
    in_india = any(is_in_place(job.location, _INDIA) for job in jobs)
    return Checked(company=company, hires_in_india=in_india)


def _load_progress(path: Path) -> list[Checked]:
    if not path.exists():
        return []
    checked = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            checked.append(Checked.model_validate_json(line))
        except ValueError:
            # Cut off when the computer stopped. The company is checked again.
            continue
    return checked


def main() -> int:
    print("Checking about 12,500 companies. This takes about 15 minutes.", flush=True)
    try:
        added = collect_companies()
    except (CollectError, JobsError) as exc:
        print(exc)
        return 1
    print(f"{added} new companies added.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
