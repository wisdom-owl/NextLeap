from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.applications.store import Applications, load_applications
from backend.jobs.links import (
    LinkJob,
    add_alert_jobs,
    change_links,
    list_links,
    load_links,
)
from backend.jobs.search import FoundJob
from backend.jobs.search import Search as JobSearch
from backend.profile.schema import Details, Personal, Profile, Role, Search

NOW = datetime.now(UTC)


def alert_job(title="Software Engineer", company="Acme", **change):
    values = {
        "source": "Naukri",
        "title": title,
        "company_name": company,
        "location": "Pune",
        "url": "https://jobs.example/1",
        "posted": NOW,
    }
    return LinkJob(**values | change)


@pytest.fixture
def profile(parsed, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    parsed.experience[0].start = (NOW - timedelta(days=880)).strftime("%b %Y")
    return Profile(
        personal=Personal(name="Asha Rao", email=None, phone=None, links=[]),
        resume=parsed,
        details=Details(),
        search=Search(roles=[Role(title="Software Engineer", added_by="you")]),
        updated_at=NOW,
    )


def listed(profile, found=()):
    jobs = list_links(
        load_links(), JobSearch(jobs=list(found)), Applications(), profile
    )
    return [job.company_name for job in jobs]


def test_leaves_out_what_does_not_suit_the_user(profile):
    add_alert_jobs(
        [
            alert_job(company="Good", experience="2-4 Yrs"),
            alert_job(company="No Details", location=""),
            alert_job(company="Too Senior", experience="8-12 Yrs"),
            alert_job(company="Abroad", location="Berlin"),
            alert_job("Senior Software Engineer", company="Level"),
            alert_job("Accountant", company="Role"),
        ]
    )
    assert set(listed(profile)) == {"Good", "No Details"}


def test_repeats_appear_once_and_old_jobs_go(profile):
    earlier = NOW - timedelta(days=2)
    add_alert_jobs(
        [
            alert_job(company="Acme India Pvt. Ltd.", posted=earlier),
            alert_job(company="Old", posted=NOW - timedelta(days=31)),
        ]
    )
    add_alert_jobs([alert_job(company="ACME", source="LinkedIn")])
    [job] = load_links().alerts
    assert (job.source, job.posted) == ("LinkedIn", NOW)


def test_prefers_the_form_that_nextleap_can_fill(profile):
    add_alert_jobs(
        [
            alert_job(company="Dale Private Limited"),
            alert_job("Software Engineer, Data", company="Dale"),
        ]
    )
    found = FoundJob(
        company="dale",
        id="1",
        company_name="Dale",
        title="Software Engineer",
        location="Pune",
        posted=NOW,
    )
    jobs = list_links(load_links(), JobSearch(jobs=[found]), Applications(), profile)
    assert [job.title for job in jobs] == ["Software Engineer, Data"]


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://jobs.example/1"])
def test_only_secure_links_are_kept(url):
    with pytest.raises(ValidationError):
        alert_job(url=url)


def test_hide_and_apply_in_the_app(client):
    title = client.get("/api/profile").json()["search"]["roles"]
    profile = client.get("/api/profile").json()
    profile["search"]["roles"] = title or [
        {"title": "Software Engineer", "added_by": "you"}
    ]
    assert client.put("/api/profile", json=profile).status_code == 200
    role = client.get("/api/profile").json()["search"]["roles"][0]["title"]
    add_alert_jobs([alert_job(role, company=name) for name in ("Fir", "Gum", "Gum 2")])

    links = client.get("/api/jobs").json()["links"]
    ids = {job["company_name"]: job["id"] for job in links}
    assert set(ids) == {"Fir", "Gum", "Gum 2"}

    hidden = client.put(f"/api/jobs/links/{ids['Fir']}/hide").json()
    assert (len(hidden["links"]), hidden["hidden"]) == (2, 1)
    assert len(client.delete("/api/jobs/hidden").json()["links"]) == 3

    after = client.put(f"/api/jobs/links/{ids['Gum']}/applied").json()["links"]
    assert "Gum" not in {job["company_name"] for job in after}
    [application] = load_applications().applications
    assert (application.company_name, application.status) == ("Gum", "applied")
    assert application.elsewhere
    assert application.url == "https://jobs.example/1"
    # Other companies from alerts are not mistaken for the same one.
    assert all(job["wait"] == "" for job in after)

    # Another job at that company comes with a warning.
    add_alert_jobs([alert_job(f"{role}, Payments", company="Gum")])
    waits = {
        j["company_name"]: j["wait"] for j in client.get("/api/jobs").json()["links"]
    }
    assert "at Gum" in waits["Gum"]

    missing = client.put("/api/jobs/links/nothing/applied")
    assert missing.status_code == 422
    assert "Reload the page" in missing.json()["detail"]


def test_leaves_out_hidden_companies_and_the_employer(profile):
    names = ("Acme India", "Birch", "Birch Pvt Ltd", "Cedar")
    add_alert_jobs([alert_job(company=name) for name in names])
    search = JobSearch(hidden_companies=["Birch"])
    jobs = list_links(load_links(), search, Applications(), profile)
    assert [job.company_name for job in jobs] == ["Cedar"]


def test_best_come_first_and_the_search_wins_over_an_alert(profile):
    add_alert_jobs([alert_job(company="Dale"), alert_job(company="Birch")])
    with change_links() as saved:
        saved.searched = [
            alert_job(company="Dale", source="Foundit", skills=["Python"]),
            alert_job(company="Cedar", skills=["Python", "SQL"]),
        ]
    jobs = list_links(load_links(), JobSearch(), Applications(), profile)
    assert [job.company_name for job in jobs] == ["Cedar", "Dale", "Birch"]
    assert jobs[1].source == "Foundit"


def test_links_in_the_main_location_come_first(profile):
    profile.details.preferred_locations = ["Bengaluru", "Pune"]
    add_alert_jobs(
        [
            alert_job(company="Birch", location="Pune", skills=["Python", "SQL"]),
            alert_job(company="Cedar", location="Bangalore"),
        ]
    )
    jobs = list_links(load_links(), JobSearch(), Applications(), profile)
    assert [(job.company_name, job.places) for job in jobs] == [
        ("Cedar", ["Bengaluru"]),
        ("Birch", ["Pune"]),
    ]
