from datetime import UTC, datetime, timedelta

import pytest

from backend.applications.store import Application, Applications
from backend.apply import greenhouse, lever
from backend.apply.forms import ApplyError, Posting
from backend.apply.sites import SITES
from backend.jobs import search as module
from backend.jobs.match import (
    Wishes,
    asks_too_much,
    is_in_place,
    title_mismatch,
    years_asked,
)
from backend.jobs.search import (
    Company,
    JobsError,
    add_companies,
    all_companies,
    find_jobs,
    hide_company,
    hide_job,
    list_found,
    list_hidden_companies,
    load_search,
    look_up_companies,
    show_company,
    show_hidden,
)
from backend.profile.schema import Details, Personal, Profile, Role, Search

NOW = datetime.now(UTC)


def wishes(places=(), months=29):
    roles = [{"software", "engineer"}, {"data", "engineer"}]
    return Wishes(roles, "India", list(places), months, [])


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("3+ years of experience in Python.", 3),
        ("You have 3-5 years of experience.", 3),
        ("3 – 5 Years", 3),
        ("Minimum two years in backend work", 2),
        ("At least 4 (four) years building APIs", 4),
        ("2 years' experience with SQL", 2),
        ("5+ years in software\n2+ years with Go", 5),
        ("8+ years of testing experience, preferably with storage", 8),
        ("2+ years of experience. 6+ years of experience is a plus.", 2),
        ("Preferred: 7+ years of experience", None),
        ("More than 30 years of investing experience", None),
        ("We have grown 10x in the last 5 years. Experience our culture.", None),
        ("Shares vest over 4 years. No experience needed.", None),
        ("A 4 year degree or experience", None),
        ("Founded 12 years ago by experienced people", None),
        ("You must be at least 18 years of age.", None),
        ("Minimum 21 years old. 2+ years of experience.", 2),
        ("We value curiosity.", None),
    ],
)
def test_years_asked(text, years):
    asked = years_asked(text)
    assert (asked and asked[0]) == years


def test_one_more_year_than_the_user_has_is_fine():
    assert not asks_too_much(3, wishes())
    assert asks_too_much(4, wishes())
    # Dates on the resume that can't be read never hide a job.
    assert not asks_too_much(15, wishes(months=None))


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        ("Software Engineer, Payments", None),
        ("Java Software Developer (Pune)", None),
        ("SDE II", None),
        ("Engineer - Data", None),
        ("Software Engineer, Technical Staff", None),
        ("Learning Partner – Data Engineering", "role"),
        ("Account Executive", "role"),
        ("Senior Software Engineer", "level"),
        ("Sr. Staff Data Engineer", "level"),
        ("Software Engineer III", "level"),
        ("Software Engineer Intern", "level"),
    ],
)
def test_titles(title, reason):
    assert title_mismatch(title, wishes()) == reason


def test_level_depends_on_the_user():
    assert title_mismatch("Senior Data Engineer", wishes(months=80)) is None
    engineer = Wishes([{"software", "engineer"}], "India", [], 29, [])
    for title in (
        "Software Engineer - Test Automation",
        "Software Engineer, QA",
        "Software Quality Assurance Engineer II",
        "Software Quality Engineer",
    ):
        assert title_mismatch(title, engineer) == "role"
    tester = Wishes([{"qa", "engineer"}], "India", [], 29, [])
    assert title_mismatch("QA Test Engineer", tester) is None
    assert title_mismatch("Quality Assurance Engineer", tester) is None
    assert title_mismatch("Software Engineer, Data Quality", engineer) is None
    manager = Wishes([{"engineering", "manager"}], "India", [], 29, [])
    assert title_mismatch("Engineering Manager", manager) is None


@pytest.mark.parametrize(
    ("location", "places", "expected"),
    [
        ("Bangalore, IND", [], True),
        ("Remote - India", [], True),
        ("Berlin; Pune, India", [], True),
        ("Remote", [], False),
        ("Indianapolis, Indiana", [], False),
        ("Hybrid in Bangalore, India", ["Bengaluru"], True),
        ("Pune, India", ["Bengaluru"], False),
        ("HSR Layout, BLR", ["Bengaluru"], True),
        ("Remote, India", ["Remote"], True),
        ("Remote, US", ["remote"], False),
        ("Berlin, Germany", ["Berlin"], True),
    ],
)
def test_places(location, places, expected):
    assert is_in_place(location, wishes(places)) is expected


@pytest.fixture
def profile(parsed):
    role = Role(title="Software Engineer", added_by="you")
    parsed.experience[0].start = (NOW - timedelta(days=880)).strftime("%b %Y")
    return Profile(
        personal=Personal(name="Asha Rao", email=None, phone=None, links=[]),
        resume=parsed,
        details=Details(),
        search=Search(roles=[role]),
        updated_at=NOW,
    )


@pytest.fixture(autouse=True)
def boards(monkeypatch, tmp_path):
    """Fake job lists by company id, each a list of (title, location, text)."""
    monkeypatch.chdir(tmp_path)
    starting = tmp_path / "companies.json"
    starting.write_text(
        '{"greenhouse": {"acorn": "Acorn", "birch": "Birch"}}', encoding="utf-8"
    )
    monkeypatch.setattr(module, "STARTING_COMPANIES", starting)
    boards = {"acorn": [], "birch": []}

    def list_jobs(company):
        if company not in boards:
            raise ApplyError("No list")
        return [
            Posting(
                company=company,
                id=str(number),
                company_name=company.title(),
                title=title,
                location=location,
                posted=NOW - timedelta(days=number),
            )
            for number, (title, location, _) in enumerate(boards[company])
        ]

    def read_description(company, job_id):
        text = boards[company][int(job_id)][2]
        if text is None:
            raise ApplyError("Closed")
        return text

    monkeypatch.setattr(greenhouse, "list_jobs", list_jobs)
    monkeypatch.setattr(greenhouse, "read_description", read_description)
    return boards


def listed(profile, *applied):
    jobs = list_found(load_search(), Applications(applications=list(applied)), profile)
    return {job.title: job for job in jobs}


def test_finds_and_sorts_jobs(boards, profile):
    boards["acorn"] = [
        ("Software Engineer, One", "Pune", "Any language."),
        ("Software Engineer, Two", "Pune", "2+ years with Python and C++"),
        ("Software Engineer, Three", "Pune", "9+ years of experience"),
        ("Senior Software Engineer", "Pune", ""),
        ("Accountant", "Pune", ""),
        ("Software Engineer, Berlin", "Berlin", ""),
        ("Software Engineer, Closed", "Pune", None),
    ]
    find_jobs(profile)
    jobs = listed(profile)
    suited = [title for title, job in jobs.items() if job.left_out is None]
    assert suited == ["Software Engineer, Two", "Software Engineer, One"]
    assert jobs["Software Engineer, Two"].skills == ["Python", "C++"]
    assert jobs["Software Engineer, Two"].experience == "2+ years"
    assert jobs["Software Engineer, Three"].left_out == "experience"
    assert jobs["Senior Software Engineer"].left_out == "level"
    assert jobs["Accountant"].left_out == "role"
    assert len(jobs) == 5


def test_old_jobs_need_more_matching_skills(boards, profile):
    # The number of a job is also its age in days.
    jobs = [("Cook", "Berlin", "")] * 131
    jobs[1] = ("Software Engineer, New", "Pune", "")
    jobs[20] = ("Software Engineer, Skilled", "Pune", "Python and C++")
    jobs[130] = ("Software Engineer, Old", "Pune", "Python and C++")
    boards["acorn"] = jobs
    find_jobs(profile)
    assert list(listed(profile)) == [
        "Software Engineer, Skilled",
        "Software Engineer, New",
        "Software Engineer, Old",
    ]


def test_hidden_and_applied_jobs(boards, profile):
    titles = ["Software Engineer, One", "Software Engineer, Two", "Software Engineer"]
    boards["acorn"] = [(title, "Pune", "") for title in titles]
    boards["birch"] = [("Software Engineer, Birch", "Pune", "")]
    find_jobs(profile)
    hide_job("acorn", "0")
    applied = Application(
        company="acorn",
        job_id="1",
        company_name="Acorn",
        title=titles[1],
        location="Pune",
        url="",
        status="applied",
        date=NOW,
    )
    jobs = listed(profile, applied)
    assert set(jobs) == {"Software Engineer", "Software Engineer, Birch"}
    assert "You applied for a similar role at Acorn" in jobs["Software Engineer"].wait
    assert jobs["Software Engineer, Birch"].wait == ""
    # Hidden jobs stay hidden after a new search, until the user asks for them.
    find_jobs(profile)
    assert titles[0] not in listed(profile)
    show_hidden()
    assert titles[0] in listed(profile)


def test_hidden_companies_and_the_current_employer(boards, profile):
    boards["acorn"] = boards["birch"] = [("Software Engineer", "Pune", "")]
    find_jobs(profile)
    [past] = [job.model_copy(deep=True) for job in profile.resume.experience]
    past.company, past.end = "Birch", "Jun 2021"
    profile.resume.experience[0].company = "Acorn India Pvt. Ltd. (Remote)"
    profile.resume.experience.append(past)

    def shown():
        jobs = list_found(load_search(), Applications(), profile)
        return {job.company_name for job in jobs}

    def hidden():
        found = list_hidden_companies(load_search(), profile)
        return {(item.name, item.is_employer) for item in found}

    # A company the user has left is shown.
    employer = profile.resume.experience[0].company
    assert (shown(), hidden()) == ({"Birch"}, {(employer, True)})
    hide_company("Birch")
    hide_company("BIRCH Ltd")
    assert (shown(), hidden()) == (set(), {(employer, True), ("BIRCH Ltd", False)})
    # Both stay as the user wants after a new search.
    show_company("Birch", profile)
    show_company(employer, profile)
    find_jobs(profile)
    assert (shown(), hidden()) == ({"Acorn", "Birch"}, set())
    hide_company("Acorn")
    assert shown() == {"Birch"}


def test_names_companies_that_cannot_be_reached(boards, profile):
    boards["acorn"] = [("Software Engineer", "Pune", "")]
    del boards["birch"]
    find_jobs(profile)
    assert load_search().unreachable == ["Birch"]
    # Without a connection, the last results are kept.
    boards.clear()
    with pytest.raises(JobsError, match="Could not reach any job list"):
        find_jobs(profile)
    assert len(load_search().jobs) == 1


def test_an_odd_job_list_does_not_stop_the_search(boards, profile, monkeypatch):
    boards["acorn"] = [("Software Engineer", "Pune", "")]
    list_jobs = greenhouse.list_jobs

    def odd(company):
        return {}["jobs"] if company == "birch" else list_jobs(company)

    monkeypatch.setattr(greenhouse, "list_jobs", odd)
    find_jobs(profile)
    assert load_search().unreachable == ["Birch"]
    assert len(load_search().jobs) == 1


def test_needs_a_role(profile):
    profile.search.roles = []
    with pytest.raises(JobsError, match="Suggest roles"):
        find_jobs(profile)


def test_adds_companies_after_looking_them_up(boards, profile):
    boards["cedarlabs"] = [("Cook", "Pune", ""), ("Cook", "Berlin", "")]
    names = ["Cedar Labs", "Acorn", "Nowhere", "https://jobs.example/1"]
    found = look_up_companies(names, profile)
    cedar, acorn, nowhere, link = found
    assert cedar.company == Company(id="cedarlabs", name="Cedarlabs")
    assert (cedar.jobs, cedar.jobs_in_place) == (2, 1)
    assert acorn.company is None  # It has no open jobs now.
    assert nowhere.company is None and link.company is None
    for _ in range(2):
        add_companies([cedar.company])
    assert [c.id for c in all_companies(load_search())] == [
        "acorn",
        "birch",
        "cedarlabs",
    ]
    assert look_up_companies(["cedar labs"], profile)[0].already_added


def test_company_on_two_systems_is_the_users_choice(boards, profile, monkeypatch):
    boards["cedar"] = [("Cook", "Pune", "")]
    posting = Posting(
        site="lever",
        company="cedar",
        id="1",
        company_name="",
        title="Software Engineer",
        location="Pune, India",
        posted=NOW,
        description="3+ years of experience",
    )
    monkeypatch.setattr(lever, "list_jobs", lambda company: [posting])
    monkeypatch.setattr(lever, "read_company_name", lambda company: "Cedar Inc")
    found = look_up_companies(["Cedar"], profile)
    assert [match.company for match in found] == [
        Company(site="greenhouse", id="cedar", name="Cedar"),
        Company(site="lever", id="cedar", name="Cedar Inc"),
    ]

    add_companies([found[1].company])
    find_jobs(profile)
    [job] = list_found(load_search(), Applications(), profile)
    # Judged by the description that came with the list.
    assert (job.company_name, job.experience) == ("Cedar Inc", "3+ years")
    assert job.url == "https://jobs.lever.co/cedar/1"


def test_starting_companies_are_usable(monkeypatch):
    monkeypatch.undo()
    companies = all_companies(module.Search())
    assert len(companies) > 50
    assert {company.site for company in companies} == set(SITES)
    assert len({(c.site, c.id) for c in companies}) == len(companies)


def test_main_location_comes_first(boards, profile):
    boards["acorn"] = [
        ("Software Engineer, Skilled", "Pune", "Python and C++"),
        ("Software Engineer, Main", "Bangalore, India", ""),
        ("Software Engineer, Both", "Pune; Bengaluru", "Python"),
    ]
    profile.details.preferred_locations = ["Bengaluru", "Pune"]
    find_jobs(profile)
    places = {title: job.places for title, job in listed(profile).items()}
    assert list(places.items()) == [
        ("Software Engineer, Both", ["Bengaluru", "Pune"]),
        ("Software Engineer, Main", ["Bengaluru"]),
        ("Software Engineer, Skilled", ["Pune"]),
    ]
