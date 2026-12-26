"""Extend the starting companies with those on the career-ops list that hire in India.

Usage: python -m backend.jobs.collect "C:\\path\\to\\career-ops\\employers\\boards"

Started by hand, about once a month. It only reads public job lists. If it is
interrupted, start it again and it goes on where it stopped.
"""

import json
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from pydantic import BaseModel

from backend.apply.forms import ApplyError, TemporaryError
from backend.apply.sites import SITES
from backend.files import write_text
from backend.jobs.match import Wishes, is_in_place
from backend.jobs.search import STARTING_COMPANIES, Company, starting_companies

PROGRESS_PATH = Path("data/collect.ndjson")
# For each system. Slow on purpose, as this reads thousands of lists.
_REQUESTS_AT_ONCE = 4
_INDIA = Wishes(roles=[], country="India", places=[], months=None, skills=[])


class CollectError(Exception):
    """The companies could not be collected. The message is safe to show."""


class Checked(BaseModel):
    """A company whose job list was read."""

    company: Company
    hires_in_india: bool


def read_boards(folder: Path) -> list[Company]:
    """Return the companies on the career-ops list that NextLeap can read."""
    companies = {}
    for site in SITES:
        for path in sorted((folder / site).glob("*.ndjson")):
            for line in path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                # European boards have separate addresses, which NextLeap doesn't use.
                if row.get("region") == "eu":
                    continue
                id = row["board"]
                company = Company(site=site, id=id, name=row.get("name") or id)
                companies[_key(company)] = company
    if not companies:
        raise CollectError(f"No company lists found in {folder}.")
    return list(companies.values())


def collect(companies: list[Company], progress: Path) -> int:
    """Check the companies, and add those that hire in India to the starting ones.

    Returns how many could not be reached. They are tried again the next time.
    """
    checked = _load_progress(progress)
    done = {_key(item.company) for item in checked}
    done |= {_key(company) for company in starting_companies()}
    left = [company for company in companies if _key(company) not in done]
    unreachable = 0
    progress.parent.mkdir(parents=True, exist_ok=True)
    with progress.open("a", encoding="utf-8") as file:
        for count, item in enumerate(_check_all(left), 1):
            if item:
                checked.append(item)
                file.write(item.model_dump_json() + "\n")
                file.flush()
            else:
                unreachable += 1
            if count % 250 == 0 or count == len(left):
                print(f"{count} of {len(left)} checked", flush=True)
    _add_to_starting([item.company for item in checked if item.hires_in_india])
    if not unreachable:
        # The next time, every company is checked again.
        progress.unlink()
    return unreachable


def _key(company: Company) -> tuple[str, str]:
    # The same company can be listed as "Acme" and "acme".
    return company.site, company.id.casefold()


def _check_all(companies: list[Company]) -> Iterator[Checked | None]:
    """Check each system's companies side by side, so a slow one delays no other."""
    pools = {site: ThreadPoolExecutor(_REQUESTS_AT_ONCE) for site in SITES}
    try:
        checks = [pools[company.site].submit(_check, company) for company in companies]
        for check in as_completed(checks):
            yield check.result()
    finally:
        for pool in pools.values():
            pool.shutdown(cancel_futures=True)


def _check(company: Company) -> Checked | None:
    try:
        jobs = SITES[company.site].list_jobs(company.id)
    except TemporaryError:
        return None
    except ApplyError:
        jobs = []
    except (KeyError, TypeError, ValueError) as exc:
        print(f"Unusable list: {company.site} {company.id} ({type(exc).__name__})")
        jobs = []
    in_india = any(is_in_place(job.location, _INDIA) for job in jobs)
    return Checked(company=company, hires_in_india=in_india)


def _load_progress(path: Path) -> list[Checked]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        return [Checked.model_validate_json(line) for line in lines]
    except ValueError as exc:
        raise CollectError(f"{path} is damaged. Delete it to start again.") from exc


def _add_to_starting(companies: list[Company]) -> None:
    """Add companies without changing the ones already there."""
    starting = {site: {} for site in SITES}
    # The known ones last, so that their names win.
    for company in [*companies, *starting_companies()]:
        starting[company.site][company.id] = company.name
    ordered = {
        site: dict(sorted(names.items(), key=lambda item: item[1].casefold()))
        for site, names in starting.items()
    }
    text = json.dumps(ordered, indent=2, ensure_ascii=False)
    write_text(STARTING_COMPANIES, text + "\n")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    try:
        unreachable = collect(read_boards(Path(sys.argv[1])), PROGRESS_PATH)
    except CollectError as exc:
        print(exc)
        return 1
    print(f"NextLeap now starts with {len(starting_companies())} companies.")
    if unreachable:
        print(f"{unreachable} could not be reached. Run this again to try them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
