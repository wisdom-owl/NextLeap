"""Read and fill the practice forms of Lever and Ashby in a hidden Edge window."""

import json
import re
from pathlib import Path

import httpx
import pytest

from backend.apply import ashby, lever, web
from backend.apply.answers import prepare
from backend.apply.filler import Task, fill, watch_submission
from backend.apply.forms import ApplyError
from backend.apply.sites import SITES, find_job
from backend.profile.schema import Details, Personal, Profile

FOLDER = Path(__file__).parent
ID = "0a1b2c3d-1111-2222-3333-444455556666"
LEVER_PAGE = (FOLDER / "practice_lever.html").read_text(encoding="utf-8")
ASHBY_PAGE = (FOLDER / "practice_ashby.html").read_text(encoding="utf-8")
LEVER_JOB = {
    "id": ID,
    "text": "Backend Engineer",
    "categories": {"location": "Pune", "allLocations": ["Pune", "Bengaluru"]},
    "country": "IN",
    "createdAt": 1795675777902,
    "descriptionPlain": "Build APIs.",
    "lists": [{"text": "You have", "content": "<li>Python</li><li>2+ years</li>"}],
    "additionalPlain": "Apply today.",
}
ASHBY_JOB = json.loads(re.search(r'json">(.*?)</script>', ASHBY_PAGE, re.DOTALL)[1])
ANSWERS = {
    "lever": {
        "question_job_location": ["Bengaluru, Karnataka"],
        "resume": ["Your resume"],
        "full_name": ["Asha Rao"],
        "email": ["asha@example.com"],
        "phone": ["+91 98765 43210"],
        "candidate-location": ["Pune, India"],
        "question_org": ["Acme"],
        "urls[LinkedIn]": ["https://www.linkedin.com/in/asha-rao/"],
        "question_c1_0": ["60 days"],
        "question_c1_1": ["No"],
        "question_c1_2": ["Summer & sun"],
        "question_c1_3": ["Git", "Excel"],
        "question_c1_4": ["10 LPA"],
        "question_c1_5": ["Your resume"],
    },
    "ashby": {
        "full_name": ["Asha Rao"],
        "email": ["asha@example.com"],
        "phone": ["+91 98765 43210"],
        "candidate-location": ["Pune, India"],
        "resume": ["Your resume"],
        "question_n1": ["60"],
        "question_n2": ["12.5"],
        "question_d1": ["2027-02-15"],
        "question_b1": ["No"],
        "question_r1": ["Delhi"],
        "question_s1": ["A friend"],
        "question_c1": ["Git", "Excel"],
        "question_t1": ["No, thank you."],
    },
}


def practice_form(site):
    if site == "lever":
        return lever.parse_form("practice", LEVER_JOB, LEVER_PAGE)
    return ashby.parse_form("practice", ID, "Practice Co", ASHBY_JOB)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        yield browser
        browser.close()


@pytest.fixture
def replies(monkeypatch):
    """Fake responses by address."""
    found = {}

    def request(method, url, **content):
        return found.get(url, httpx.Response(404, text="<title>Not found</title>"))

    monkeypatch.setattr(web._client, "request", request)
    return found


@pytest.fixture
def make_task(tmp_path):
    def make(site):
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")
        return Task(
            form=practice_form(site),
            url="",
            answers=ANSWERS[site],
            resume=resume,
            resume_name="Asha_Rao_Resume.pdf",
        )

    return make


def open_page(browser, site):
    page = browser.new_page()
    page.goto((FOLDER / f"practice_{site}.html").as_uri())
    SITES[site].wait_until_ready(page)
    return page


@pytest.mark.parametrize(
    ("link", "found"),
    [
        (f"https://jobs.lever.co/acme/{ID}/apply?x=1", ("lever", "acme", ID)),
        (f"https://jobs.lever.co/acme/{ID}", ("lever", "acme", ID)),
        (f"https://jobs.ashbyhq.com/Acme%20Co/{ID}", ("ashby", "Acme Co", ID)),
        (f"https://jobs.ashbyhq.com/a/{ID}/application", ("ashby", "a", ID)),
        ("https://boards.greenhouse.io/acme/jobs/42", ("greenhouse", "acme", "42")),
    ],
)
def test_finds_the_system_of_a_link(link, found):
    assert find_job(link) == found


@pytest.mark.parametrize(
    "link", ["https://jobs.lever.co/acme", "https://jobs.ashbyhq.com/acme", "acme"]
)
def test_explains_unusable_links(link):
    with pytest.raises(ApplyError):
        find_job(link)


def test_reads_lever_questions():
    form = practice_form("lever")
    assert form.job.company_name == "Practice Co"
    assert form.job.location == "Pune; Bengaluru, India"
    # Voluntary ones, such as pronouns and marketing, are left on the form.
    assert [(q.id, q.kind, q.required) for q in form.questions] == [
        ("question_job_location", "choice", True),
        ("resume", "file", True),
        ("full_name", "text", True),
        ("email", "text", True),
        ("phone", "text", True),
        ("candidate-location", "search", False),
        ("question_org", "text", True),
        ("urls[LinkedIn]", "text", True),
        ("urls[Naukri]", "text", False),
        ("question_c1_0", "text", True),
        ("question_c1_1", "choice", True),
        ("question_c1_2", "choice", False),
        ("question_c1_3", "choices", True),
        ("question_c1_4", "long_text", True),
        ("question_c1_5", "file", True),
        ("question_c1_6", "other", True),
    ]
    labels = {q.id: q.label for q in form.questions}
    assert labels["full_name"] == "Full name"
    assert labels["question_c1_1"] == "Are you open to relocating to Pune?"


def test_reads_ashby_questions():
    form = practice_form("ashby")
    assert form.job.location == "Pune; Bengaluru"
    assert [(q.id, q.kind) for q in form.questions] == [
        ("full_name", "text"),
        ("email", "text"),
        ("phone", "text"),
        ("candidate-location", "search"),
        ("resume", "file"),
        ("question_n1", "number"),
        ("question_n2", "number"),
        ("question_d1", "date"),
        ("question_b1", "choice"),
        ("question_r1", "choice"),
        ("question_s1", "choice"),
        ("question_c1", "choices"),
        ("question_t1", "long_text"),
        ("question_x1", "other"),
    ]


@pytest.mark.parametrize("site", ["lever", "ashby"])
def test_answers_from_the_profile(site):
    profile = Profile(
        personal=Personal(
            name="Asha Rao", email="asha@example.com", phone="98765", links=[]
        ),
        resume={
            **dict.fromkeys(["experience", "projects", "skills"], []),
            **dict.fromkeys(["achievements", "education"], []),
            "summary": None,
            "location": "Pune, India",
        },
        details=Details(notice_period_days=60, current_ctc_lpa=12),
        updated_at="2026-01-01T00:00:00Z",
    )
    form = practice_form(site)
    form.questions = [
        q
        for q in form.questions
        if q.id.startswith(("full", "email", "phone", "cand", "resume", "question_n"))
        or q.kind in ("other", "file")
    ]
    answers, _ = prepare(form, profile, "", {}, True)
    given = {id: answer.values for id, answer in answers.items()}
    assert given["full_name"] == ["Asha Rao"]
    assert given["candidate-location"] == ["Pune, India"]
    assert given["resume"] == ["Your resume"]
    if site == "lever":
        # A second place for the same file.
        assert given["question_c1_5"] == ["Your resume"]
        assert answers["question_c1_6"].status == "form"
    else:
        assert given["question_n1"] == ["60"]
        # In lakhs or rupees? Only the user can say.
        assert answers["question_n2"].status == "ask"
        assert answers["question_x1"].status == "form"


def test_fills_lever_over_the_pages_own_guesses(browser, make_task):
    page = open_page(browser, "lever")
    task = make_task("lever")
    result = fill(page, task)
    assert result.problems == []
    assert result.filled == len(ANSWERS["lever"])
    shown = page.evaluate("""() => [...new FormData(form)]
        .filter(([, value]) => value !== "" && !String(value).startsWith("{"))
        .map(([name, value]) => [name, value.name ?? value])""")
    assert shown == [
        ["opportunityLocationId", "b2"],
        ["resume", "Asha_Rao_Resume.pdf"],
        ["name", "Asha Rao"],
        ["email", "asha@example.com"],
        ["phone", "+91 98765 43210"],
        ["location", "Pune, Maharashtra, IND"],
        ["selectedLocation", "Pune, Maharashtra, IND"],
        ["org", "Acme"],
        ["urls[LinkedIn]", "https://www.linkedin.com/in/asha-rao/"],
        ["cards[c1][field0]", "60 days"],
        ["cards[c1][field1]", "No"],
        ["cards[c1][field2]", "Summer & sun"],
        ["cards[c1][field3]", "Git"],
        ["cards[c1][field3]", "Excel"],
        ["cards[c1][field4]", "10 LPA"],
        ["cards[c1][field5]", "Asha_Rao_Resume.pdf"],
        ["cards[c1][field6]", "50"],
        ["consent[marketing]", "0"],
    ]
    page.close()


def test_fills_ashby(browser, make_task):
    page = open_page(browser, "ashby")
    task = make_task("ashby")
    result = fill(page, task)
    # The number is filled in; the consent next to it is the user's.
    assert [p.reason for p in result.problems] == [ashby.TEXTING_NOTE]
    assert page.locator("#p1").input_value() == "+91 98765 43210"
    shown = {
        path: page.locator(f"#{path}").input_value()
        for path in ("_systemfield_name", "_systemfield_location", "n2", "d1", "s1")
    }
    assert shown == {
        "_systemfield_name": "Asha Rao",
        "_systemfield_location": "Pune, Maharashtra, India",
        "n2": "12.5",
        "d1": "02/15/2027",
        "s1": "A friend",
    }
    ticked = page.locator("input:checked").evaluate_all("x => x.map(e => e.id)")
    assert ticked == ["r1-1", "c1-0", "c1-2"]
    assert page.locator('[aria-pressed="true"]').inner_text() == "no"
    page.close()


def test_place_in_a_list_of_countries(browser, make_task, monkeypatch):
    monkeypatch.setattr("backend.apply.controls.WAIT_MS", 600)
    page = open_page(browser, "ashby")
    task = make_task("ashby")
    task.answers = {"candidate-location": ["Lima, Peru"]}
    [problem] = fill(page, task).problems
    assert problem.reason == "This option isn't in the list: Lima, Peru"
    task.answers = {"candidate-location": ["Oslo, Norway"]}
    assert fill(page, task).problems == []
    assert page.locator("#_systemfield_location").input_value() == "Norway"
    page.close()


def test_reports_what_the_form_does_not_take(browser, make_task, monkeypatch):
    monkeypatch.setattr("backend.apply.controls.WAIT_MS", 600)
    page = open_page(browser, "ashby")
    task = make_task("ashby")
    task.answers = {
        "question_n2": ["12 LPA"],
        "question_d1": ["soon"],
        "question_s1": ["A newspaper"],
    }
    assert [p.reason for p in fill(page, task).problems] == [
        "The form only takes a number here, not: 12 LPA",
        "This isn't a date: soon",
        "This option isn't in the list: A newspaper",
    ]
    page.close()


SUCCESS = {"applicationFormResult": {"__typename": "FormSubmitSuccess"}}
CORRECTIONS = {"applicationFormResult": {"__typename": "FormRender"}}
BLOCKED = SUCCESS | {"messages": {"blockMessageForCandidateHtml": "Too many"}}


@pytest.mark.parametrize(
    ("site", "status", "reply", "applied", "ending"),
    [
        ("lever", 200, "", 1, "unsure"),
        ("lever", 400, "", 0, "not_submitted"),
        ("ashby", 200, SUCCESS, 1, "unsure"),
        ("ashby", 200, CORRECTIONS, 0, "not_submitted"),
        ("ashby", 200, BLOCKED, 0, "not_submitted"),
        ("ashby", 200, {}, 0, "unsure"),
        ("ashby", 500, SUCCESS, 0, "not_submitted"),
    ],
)
def test_notices_a_submission(browser, site, status, reply, applied, ending):
    html = LEVER_PAGE if site == "lever" else ASHBY_PAGE
    context = browser.new_context()

    def answer(route):
        if route.request.method == "GET":
            route.fulfill(body=html, content_type="text/html")
        elif site == "ashby":
            route.fulfill(status=status, json={"data": {"submit": reply}})
        elif status == 200:
            thanks = f"<script>location = '/practice/{ID}/thanks'</script>"
            route.fulfill(body=thanks, content_type="text/html")
        else:
            route.fulfill(status=status, body="Refused")

    context.route("**/*", answer)
    confirmed = []
    job = practice_form(site).job
    outcome = watch_submission(context, job, lambda: confirmed.append(True))
    page = context.new_page()
    ending_of_link = "apply" if site == "lever" else "application"
    page.goto(f"https://practice.example/practice/{ID}/{ending_of_link}")
    page.evaluate("document.forms[0]?.setAttribute('novalidate', '')")
    assert outcome() == "not_submitted"
    with page.expect_response(lambda response: response.request.method == "POST"):
        page.get_by_role("button", name=re.compile("Submit Application", re.I)).click()
    page.wait_for_timeout(300)
    assert (len(confirmed), outcome()) == (applied, ending)
    context.close()


def test_lists_lever_jobs(replies):
    url = "https://api.lever.co/v0/postings/acme"
    replies[url] = httpx.Response(200, json=[LEVER_JOB])
    [job] = lever.list_jobs("acme")
    assert (job.site, job.id, job.title) == ("lever", ID, "Backend Engineer")
    assert job.location == "Pune; Bengaluru, India"
    assert job.posted.year == 2026
    assert "2+ years" in job.description.splitlines()
    # Kept out of saved files, as descriptions are long.
    assert "description" not in job.model_dump()
    with pytest.raises(ApplyError):
        lever.list_jobs("nobody")


def test_lists_ashby_jobs(replies):
    job = {
        "id": ID,
        "title": "AI Engineer",
        "location": "Bengaluru",
        "secondaryLocations": [{"location": "Remote"}],
        "address": {"postalAddress": {"addressCountry": "India"}},
        "publishedAt": "2026-11-05T02:20:02.702+00:00",
        "isListed": True,
        "descriptionPlain": "Python",
    }
    url = "https://api.ashbyhq.com/posting-api/job-board/acme"
    unlisted = job | {"isListed": False}
    replies[url] = httpx.Response(200, json={"jobs": [job, unlisted]})
    [found] = ashby.list_jobs("acme")
    assert found.location == "Bengaluru; Remote, India"
    assert found.description == "Python"


def test_closed_jobs(replies):
    with pytest.raises(ApplyError, match="isn't open anymore"):
        lever.read_form("acme", ID)
    url = f"https://api.lever.co/v0/postings/acme/{ID}"
    replies[url] = httpx.Response(200, json=LEVER_JOB)
    with pytest.raises(ApplyError, match="only on its own site"):
        lever.read_form("acme", ID)
    replies[ashby._FORM_URL] = httpx.Response(200, json={"data": {"jobPosting": None}})
    with pytest.raises(ApplyError, match="isn't open anymore"):
        ashby.read_form("acme", ID)
    replies[ashby._FORM_URL] = httpx.Response(200, text="New design")
    with pytest.raises(ApplyError, match="can't read this form"):
        ashby.read_form("acme", ID)


def test_tries_twice_to_reach_a_site(monkeypatch):
    tries = []

    def request(*args, **kwargs):
        tries.append(args)
        if len(tries) == 1:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json=[LEVER_JOB])

    monkeypatch.setattr(web._client, "request", request)
    assert len(lever.list_jobs("acme")) == 1


def test_company_names(replies):
    replies["https://jobs.lever.co/acme"] = httpx.Response(200, text="<title>A</title>")
    replies["https://jobs.ashbyhq.com/acme"] = httpx.Response(200, text=ASHBY_PAGE)
    assert lever.read_company_name("acme") == "A"
    assert lever.read_company_name("nobody") == "nobody"
    assert ashby.read_company_name("acme") == "Practice Co"
    assert ashby.read_company_name("nobody") == "nobody"
