from datetime import UTC, datetime, timedelta

import httpx
import pytest

from backend.apply import web
from backend.jobs.freehire import find_links
from backend.jobs.links import load_links
from backend.profile.schema import Details, Personal, Profile, Role, Search

NOW = datetime.now(UTC)


def row(title="Software Engineer", company="Acme", **change):
    values = {
        "public_slug": "one",
        "source": "foundit",
        "source_type": "aggregator",
        "title": title,
        "company": company,
        "location": "Pune, India",
        "description": "You know Python and have 2-4 years of experience.",
        "apply_url": "https://freehire.me/go/one",
        "posted_at": NOW.isoformat(),
    }
    return values | change


@pytest.fixture
def profile(parsed, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    parsed.experience[0].start = (NOW - timedelta(days=880)).strftime("%b %Y")
    role = Role(
        title="Software Engineer",
        similar_titles=["Backend Engineer", 'SDE "II"'],
        added_by="you",
    )
    return Profile(
        personal=Personal(name="Asha Rao", email=None, phone=None, links=[]),
        resume=parsed,
        details=Details(),
        search=Search(roles=[role]),
        updated_at=NOW,
    )


@pytest.fixture
def freehire(monkeypatch):
    """A fake freehire.me. Its rows and the questions it got."""
    monkeypatch.setattr(web, "_SPACING", {})
    rows, asked = [], []

    def answer(method, url, params):
        asked.append(params)
        start = int(params["offset"])
        page = rows[start : start + int(params["limit"])]
        return httpx.Response(200, json={"data": page, "meta": {"total": len(rows)}})

    monkeypatch.setattr(web._client, "request", answer)
    return rows, asked


def test_keeps_the_jobs_that_suit_the_user(profile, freehire):
    freehire[0].extend(
        [
            row(),
            row(company="Remote", location="", work_mode="remote"),
            row(company="Says Less", description="", enrichment=None),
            row(company="Too Senior", description="8+ years of experience"),
            # Only freehire.me worked out the years.
            row(
                company="Too Senior 2",
                description="",
                enrichment={"experience_years_min": 9},
            ),
            row("Software Engineer | 12+ Years", company="In The Title"),
            row(company="Abroad", location="Berlin, Germany"),
            row("Senior Software Engineer", company="Level"),
            row(company="Unsafe", apply_url="javascript:alert(1)"),
        ]
    )
    assert find_links(profile) == ""
    jobs = {job.company_name: job for job in load_links().searched}
    assert set(jobs) == {"Acme", "Remote", "Says Less"}
    acme = jobs["Acme"]
    assert (acme.source, acme.experience, acme.skills) == (
        "Foundit",
        "2-4 years",
        ["Python"],
    )
    assert jobs["Remote"].location == "Remote, India"


def test_sends_only_the_titles_and_the_country(profile, freehire):
    find_links(profile)
    [question] = freehire[1]
    titles = 'title:"software engineer" OR title:"backend engineer" OR title:"sde ii"'
    assert (question["q"], question["countries"]) == (titles, "in")
    assert not any(word in str(question) for word in ("Asha", "Pune", "Python"))


def test_reads_every_page_and_all_titles(profile, freehire):
    profile.search.roles[0].similar_titles = [f"Engineer {n}" for n in range(5)]
    freehire[0].extend(row(company=f"Company {n}") for n in range(230))
    find_links(profile)
    assert len(load_links().searched) == 230
    offsets = sorted(question["offset"] for question in freehire[1])
    assert offsets == ["0", "0", "100", "100", "200", "200"]


def test_prefers_the_employers_own_page(profile, freehire):
    own = {"source": "workday", "source_type": "ats"}
    freehire[0].extend([row(company="ACME Pvt. Ltd.", **own), row()])
    find_links(profile)
    [job] = load_links().searched
    assert job.source == "Workday"


def test_shows_the_best_of_many_openings_with_one_title(profile, freehire):
    best = {"source": "linkedin", "description": "Python and C++."}
    freehire[0].extend([row(source="naukri"), row(**best), row(source="indeed")])
    find_links(profile)
    [job] = load_links().searched
    assert (job.source, job.skills) == ("LinkedIn", ["Python", "C++"])


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (httpx.Response(400, json={"error": "No"}), "Could not search"),
        (httpx.Response(200, text="<html>"), "could not understand"),
        (httpx.Response(200, json={"data": []}), "could not understand"),
        (
            httpx.Response(
                200,
                json={"data": [], "meta": {"total": 0, "ignored_params": ["q"]}},
            ),
            "could not understand",
        ),
    ],
)
def test_a_problem_keeps_the_last_jobs(profile, freehire, monkeypatch, answer, problem):
    freehire[0].append(row())
    find_links(profile)
    works = web._client.request
    monkeypatch.setattr(web._client, "request", lambda *args, **kwargs: answer)
    assert problem in find_links(profile)
    saved = load_links()
    assert problem in saved.problem
    assert len(saved.searched) == 1

    # A closed job goes with the next search that works.
    monkeypatch.setattr(web._client, "request", works)
    freehire[0].clear()
    find_links(profile)
    saved = load_links()
    assert (saved.searched, saved.problem) == ([], "")


def test_other_countries_are_not_searched(profile, freehire):
    profile.resume.location = "Berlin, Germany"
    assert "only for jobs in India" in find_links(profile)
    assert freehire[1] == []


def test_a_job_without_a_source_type_is_kept_but_not_preferred(profile, freehire):
    unknown = row(company="Beta")
    del unknown["source_type"]
    both = row(source="workday", source_type="ats")
    copy = row(source="sitemap")
    del copy["source_type"]
    freehire[0].extend([unknown, both, copy])
    assert find_links(profile) == ""
    jobs = {job.company_name: job.source for job in load_links().searched}
    assert jobs == {"Acme": "Workday", "Beta": "Foundit"}


def test_one_unreadable_job_does_not_lose_the_others(profile, freehire):
    broken = row(company="Broken")
    del broken["title"]
    freehire[0].extend([broken, row()])
    assert find_links(profile) == ""
    assert [job.company_name for job in load_links().searched] == ["Acme"]


def test_says_so_when_no_job_can_be_read(profile, freehire):
    broken = row()
    del broken["title"]
    freehire[0].extend([broken, broken])
    assert "could not understand" in find_links(profile)
