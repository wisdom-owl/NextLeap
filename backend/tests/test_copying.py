from datetime import UTC, datetime, timedelta

import pytest

from backend.apply.copying import list_details
from backend.apply.saved import SavedAnswer
from backend.profile.schema import Details, Education, Personal, Profile

NOW = datetime.now(UTC)


@pytest.fixture
def profile(parsed):
    parsed.education = [
        Education(
            institution="Practice Institute",
            degree="B.Tech",
            date="2017 – 2021",
            grade=None,
            notes=[],
        )
    ]
    return Profile(
        personal=Personal(
            name="Asha Rao", email="asha@example.com", phone=None, links=[]
        ),
        resume=parsed,
        details=Details(expected_ctc_lpa=18, notice_period_days=60),
        updated_at=NOW,
    )


def saved(question, used_for="any", days_ago=0):
    return SavedAnswer(
        question=question,
        used_for=used_for,
        values=["My answer"],
        saved_at=NOW - timedelta(days=days_ago) + timedelta(minutes=1),
    )


def groups(profile, *answers):
    found = list_details(profile, {str(n): item for n, item in enumerate(answers)})
    return {group.title: {d.label: d for d in group.details} for group in found}


def test_lists_details_by_group(profile):
    found = groups(profile)
    assert found["Contact"]["Email"].text == "asha@example.com"
    assert found["Common questions"]["Expected pay"].text == "18 LPA"
    assert found["Common questions"]["Notice period"].text == "60 days"
    job = found["Engineer at Acme"]
    assert (job["Company"].text, job["Start"].text) == ("Acme", "Jul 2021")
    assert "Cut invoice errors by 40%" in job["What you did"].text
    assert found["Practice Institute"]["Degree"].text == "B.Tech"
    assert "Python" in found["Skills"]["Skills"].text


def test_leaves_out_what_is_unknown(profile):
    found = groups(profile)
    assert "Phone" not in found["Contact"]
    assert "Current pay" not in found["Common questions"]
    assert "Grade" not in found["Practice Institute"]
    assert "Your saved answers" not in found


def test_only_answers_that_fit_every_company(profile):
    found = groups(
        profile,
        saved("Do you know Python?"),
        saved("Why do you want to work here?", "company:acorn"),
        saved("Do you need a visa?", "place:India"),
    )
    assert list(found["Your saved answers"]) == ["Do you know Python?"]


def test_warns_about_answers_older_than_the_profile(profile):
    found = groups(
        profile,
        saved("Expected monthly pay", days_ago=2),
        saved("Do you know Python?", days_ago=2),
    )
    answers = found["Your saved answers"]
    assert "before you last changed" in answers["Expected monthly pay"].note
    assert answers["Do you know Python?"].note == ""
