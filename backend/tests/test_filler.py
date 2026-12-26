"""Fill the practice form in a real, hidden Edge window."""

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from backend.apply.filler import Task, fill, watch_submission
from backend.apply.forms import Job, Question
from backend.apply.greenhouse import parse_form, wait_until_ready

PRACTICE = Path(__file__).with_name("practice_form.html")
JOB = Job(company="practice", id="1", company_name="", title="", location="")
ANSWERS = {
    "first_name": ["Asha"],
    "country": ["India"],
    "phone": ["+91 98765 43210"],
    "candidate-location": ["Pune, India"],
    "resume": ["Your resume"],
    "question_2": ["60 days"],
    "question_5[]": ["A book", "A kettle"],
}


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    page.goto(PRACTICE.as_uri())
    wait_until_ready(page)
    yield page
    page.close()


@pytest.fixture
def task(tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF")
    return Task(
        form=parse_form("practice", "1", PRACTICE.read_text(encoding="utf-8")),
        url="",
        answers=ANSWERS,
        resume=resume,
        resume_name="Asha_Rao_Resume.pdf",
    )


def test_fills_every_kind_of_field_without_submitting(page, task):
    result = fill(page, task)
    assert result.problems == []
    assert result.filled == len(ANSWERS)
    assert page.locator("#first_name").input_value() == "Asha"
    assert page.locator("#phone").input_value() == "98765 43210"
    chosen = page.locator(".select__single-value").all_inner_texts()
    assert chosen == ["+91", "Pune, Maharashtra, India", "60 days"]
    ticked = page.locator("input:checked").evaluate_all("x => x.map(e => e.id)")
    assert ticked == ["question_5[]_1", "question_5[]_3"]
    assert page.get_by_text("Asha_Rao_Resume.pdf").count() == 1
    assert page.locator("#sent").inner_text() == ""


@pytest.mark.parametrize(
    ("race", "chosen"),
    [
        ("Asian", ["No", "Asian"]),
        ("Hispanic or Latino", ["Yes"]),
        ("Decline To Self Identify", ["Decline To Self Identify"]),
    ],
)
def test_race_is_asked_in_two_steps(page, task, race, chosen):
    """The page asks about being Hispanic first, and shows Race only after "No"."""
    page.evaluate("""() => {
        const decline = "Decline To Self Identify"
        addList("hispanic_ethnicity", "Hispanic?", ["Yes", "No", decline])
        form.addEventListener("click", (event) => {
            if (event.target.textContent === "No") addList("race", "Race", ["Asian"])
        }, true)
    }""")
    options = ["Asian", "Hispanic or Latino", "Decline To Self Identify"]
    task.form.questions = [
        Question(id="race", label="Race", required=True, kind="choice", options=options)
    ]
    task.answers = {"race": [race]}

    assert fill(page, task).problems == []
    assert page.locator(".select__single-value").all_inner_texts() == chosen


def test_reports_what_it_could_not_fill(page, task, monkeypatch):
    monkeypatch.setattr("backend.apply.controls.WAIT_MS", 600)
    page.locator("#first_name").evaluate("e => e.maxLength = 2")
    page.locator("#first_name").evaluate("e => e.oninput = () => { e.value = 'As' }")
    page.locator("#question_1").evaluate("e => e.remove()")
    task.resume.unlink()
    task.answers = {
        "first_name": ["Asha"],
        "last_name": ["Rao"],
        "candidate-location": ["Atlantis"],
        "resume": ["Your resume"],
        "question_1": ["https://example.com"],
    }
    result = fill(page, task)
    assert result.filled == 1
    assert [(p.question, p.reason) for p in result.problems] == [
        ("Resume/CV", "Upload your resume on the Profile page."),
        ("First Name", "The form changed it to: As"),
        ("Candidate Location", "This option isn't in the list: Atlantis"),
        ("LinkedIn Profile", "It didn't respond."),
    ]


@pytest.mark.parametrize(
    ("reply", "applied", "ending"),
    [
        (200, 1, "unsure"),
        # Refused, for example by the CAPTCHA.
        (428, 0, "not_submitted"),
    ],
)
def test_notices_a_submission(browser, reply, applied, ending):
    context = browser.new_context()

    def answer(route):
        if route.request.method == "POST":
            route.fulfill(status=reply)
        elif "confirmation" in route.request.url:
            route.fulfill(body="Thank you", content_type="text/html")
        else:
            route.fulfill(path=PRACTICE, content_type="text/html")

    context.route("**/*", answer)
    page = context.new_page()
    confirmed = []
    outcome = watch_submission(context, JOB, lambda: confirmed.append(True))
    page.goto("http://practice.example/embed/job_app?for=practice&token=1")
    assert outcome() == "not_submitted"
    with page.expect_response(lambda response: response.request.method == "POST"):
        page.get_by_role("button", name="Submit application").click()
    if applied:
        page.wait_for_url("**/confirmation*")
    assert (len(confirmed), outcome()) == (applied, ending)
    context.close()


def test_other_confirmation_pages_do_not_count(browser):
    context = browser.new_context()
    context.route("**/*", lambda route: route.fulfill(body="Thank you"))
    confirmed = []
    watch_submission(context, JOB, lambda: confirmed.append(True))
    page = context.new_page()
    page.goto("http://practice.example/embed/job_app/confirmation?token=11")
    assert confirmed == []
    context.close()
