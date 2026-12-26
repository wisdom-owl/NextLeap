from datetime import date

import pytest

from backend.profile.experience import months_worked
from backend.profile.schema import Experience

TODAY = date(2026, 12, 26)


def job(start, end):
    return Experience(
        company="Acme",
        title=None,
        location=None,
        start=start,
        end=end,
        projects=[],
        highlights=[],
    )


@pytest.mark.parametrize(
    ("start", "end", "months"),
    [
        ("Jul 2024", "Present", 29),
        ("July 2024", "till date", 29),
        ("Sept. 2020", "Mar 2021", 6),
        ("1 May 2020", "May 31, 2021", 12),
        ("07/2024", "12/2024", 5),
        ("15/07/2024", "2024-12", 5),
        ("2019", "2022", 36),
        ("Jan 2026", "Jan 2028", 11),
    ],
)
def test_reads_date_styles(start, end, months):
    assert months_worked([job(start, end)], TODAY) == months


def test_overlapping_jobs_count_once():
    jobs = [
        job("Jan 2022", "Jan 2023"),
        job("Jan 2020", "Jan 2021"),
        job("Jul 2020", "Oct 2020"),
        job("Oct 2020", "Jul 2021"),
    ]
    assert months_worked(jobs, TODAY) == 18 + 12


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (None, "Present"),
        ("Jul 2024", None),
        ("Summer 2024", "Present"),
        ("13/2024", "Present"),
        ("Jul 2024", "Jul 2023"),
    ],
)
def test_unreadable_dates_are_not_guessed(start, end):
    jobs = [job("Jan 2020", "Jan 2021"), job(start, end)]
    assert months_worked(jobs, TODAY) is None


def test_no_jobs():
    assert months_worked([], TODAY) == 0
