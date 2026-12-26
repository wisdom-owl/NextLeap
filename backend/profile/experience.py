"""Read the jobs on a resume, such as how long someone has worked."""

import calendar
import re
from datetime import date

from backend.profile.schema import Experience

_MONTHS = [name.lower() for name in calendar.month_abbr[1:]]
# "Jul 2024", "July 2024" or "July 1, 2024"
_MONTH_NAME = re.compile(
    rf"\b({'|'.join(_MONTHS)})[a-z]*\b\D*(?:\d{{1,2}}\D+)?(\d{{4}})"
)
_MONTH_YEAR = re.compile(r"\b(\d{1,2})[/.-](\d{4})\b")
_YEAR_MONTH = re.compile(r"\b(\d{4})[/.-](\d{1,2})\b")
_ONGOING = {"present", "current", "now", "today", "ongoing", "till date", "to date"}


def months_worked(jobs: list[Experience], today: date) -> int | None:
    """Return the months covered by the jobs, or None if a date can't be read.

    Time in overlapping jobs counts once.
    """
    now = _month_number(today.year, today.month)
    periods = []
    for job in jobs:
        start = parse_month(job.start, now)
        end = parse_month(job.end, now)
        if start is None or end is None or start > end:
            return None
        periods.append((start, min(end, now)))

    total = 0
    counted_until = 0
    for start, end in sorted(periods):
        total += max(0, end - max(start, counted_until))
        counted_until = max(counted_until, end)
    return total


def is_current(job: Experience) -> bool:
    """Say whether a job is still going on."""
    return (job.end or "").strip().lower() in _ONGOING


def parse_month(text: str | None, now: int) -> int | None:
    """Return a date as a count of months, or None if it can't be read."""
    text = (text or "").strip().lower()
    if text in _ONGOING:
        return now
    if match := _MONTH_NAME.search(text):
        return _month_number(int(match[2]), _MONTHS.index(match[1]) + 1)
    if match := _YEAR_MONTH.search(text):
        return _month_number(int(match[1]), int(match[2]))
    if match := _MONTH_YEAR.search(text):
        return _month_number(int(match[2]), int(match[1]))
    if re.fullmatch(r"\d{4}", text):
        # Using the same month for every bare year keeps "2019 - 2022" at 3 years.
        return _month_number(int(text), 1)
    return None


def _month_number(year: int, month: int) -> int | None:
    return year * 12 + month if 1 <= month <= 12 else None


def work_done(job: Experience) -> list[str]:
    """Return every line about a job, including those of its projects."""
    of_projects = (line for project in job.projects for line in project.highlights)
    return [*job.highlights, *of_projects]
