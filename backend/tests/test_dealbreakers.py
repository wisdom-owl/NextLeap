from datetime import UTC, datetime, timedelta

import pytest

from backend.apply.answers import Answer
from backend.apply.dealbreakers import find_dealbreakers
from backend.apply.forms import Form, Job, Question
from backend.batch import prepare
from backend.profile.schema import Details, Personal, Profile

NOW = datetime.now(UTC)


@pytest.fixture
def profile(parsed):
    """About 29 months of experience, in Pune, and not willing to move."""
    parsed.experience[0].start = (NOW - timedelta(days=880)).strftime("%b %Y")
    parsed.location = "Pune, India"
    return Profile(
        personal=Personal(name="Asha Rao", email=None, phone=None, links=[]),
        resume=parsed,
        details=Details(relocate=False),
        updated_at=NOW,
    )


def check(profile, *labels, location="Hyderabad, India", answer="", kind="text"):
    questions = [
        Question(id=str(n), label=label, required=True, kind=kind)
        for n, label in enumerate(labels)
    ]
    job = Job(
        company="acorn", id="1", company_name="Acorn", title="Cook", location=location
    )
    answers = {q.id: Answer(values=[answer], status="ready") for q in questions}
    form = Form(job=job, questions=questions)
    return find_dealbreakers(form, profile, answers if answer else {})


@pytest.mark.parametrize(
    ("label", "warns"),
    [
        ("Do you have at least 5 years of experience?", True),
        ("Do you have 6+ years of software development experience?", True),
        # Nobody has more years with one skill than in total.
        ("Do you have at least five (5) years of experience with Python?", True),
        ("Do you have at least two (2) years of experience with Python?", False),
        ("Do you have 3+ years of experience?", False),
        ("How many years of experience do you have with software engineering?", False),
        ("Have you worked here in the last 5 years?", False),
    ],
)
def test_years(profile, label, warns):
    found = check(profile, label)
    assert bool(found) is warns
    if warns:
        assert found[0].startswith(f'Asks "{label}" Your resume shows 2 years')


@pytest.mark.parametrize(
    "label",
    [
        "If needed, are you willing to relocate for this opportunity?",
        "Are you ready to work in Hybrid Mode/ 2 days WFO?",
        "Can you work from the office 5 days a week?",
    ],
)
def test_place(profile, label):
    [found] = check(profile, label)
    assert "The job is in Hyderabad, India" in found
    # Near home, remote, or in no city that is known.
    for location in ("Pune, India", "Remote, India", "India", ""):
        assert check(profile, label, location=location) == []
    profile.details.preferred_locations = ["Hyderabad"]
    assert check(profile, label) == []


@pytest.mark.parametrize("relocate", [True, None])
def test_place_needs_a_clear_no(profile, relocate):
    profile.details.relocate = relocate
    assert check(profile, "Are you willing to relocate?") == []


def test_work_permission(profile):
    may_work = "Are you legally authorized to work in India?"
    assert "You answered No" in check(profile, may_work, answer="No")[0]
    assert check(profile, may_work, answer="Yes") == []
    assert check(profile, may_work) == []
    sponsor = "Will you require sponsorship to be authorized to work in the US?"
    assert check(profile, sponsor, answer="No") == []


def test_unreadable_dates_never_warn(profile):
    profile.resume.experience[0].start = "a while ago"
    assert check(profile, "Do you have at least 15 years of experience?") == []


def test_agreements_are_not_questions(profile):
    label = "I confirm I have 10+ years of experience"
    assert check(profile, label, kind="consent") == []


def test_one_warning_of_each_kind(profile):
    long = "Do you have 8+ years of experience " + "with many things " * 20
    found = check(profile, long, "Do you have 9+ years of experience?")
    assert len(found) == 1
    assert len(found[0]) < 260


def test_batch_shows_them_and_opens_those_forms_last(client, world):
    label = "Do you have at least 15 years of experience?"
    years = Question(id="question_9", label=label, required=False, kind="text")
    world.questions = {"acorn": [years], "birch": [], "cedar": []}
    keys = [{"company": name, "id": "1"} for name in world.questions]
    client.post("/api/batch", json=keys)
    while prepare.prepare_next():
        pass
    items = client.get("/api/batch").json()["items"]
    assert [len(item["dealbreakers"]) for item in items] == [1, 0, 0]

    client.put("/api/batch/reviewing", json={"reviewing": True})
    for name in ("birch", "cedar", "acorn"):
        prepare.open_next()
        assert world.tasks[-1].form.job.company == name
        world.close(name, "not_submitted")
