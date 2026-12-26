from datetime import UTC, datetime, timedelta

import pytest

from backend.apply import answers as module
from backend.apply.answers import check_answers, prepare, remember
from backend.apply.forms import ApplyError, Form, Job, Question
from backend.apply.saved import load_answers, save_answers
from backend.apply.suggest import Suggestion
from backend.llm.client import LLMError
from backend.profile.schema import Details, Personal, Profile

YES_NO = ["Yes", "No"]


@pytest.fixture
def profile(parsed):
    return Profile(
        personal=Personal(
            name="Asha Rao",
            email="asha@example.com",
            phone="+91 98765 43210",
            links=["https://www.linkedin.com/in/asha-rao/"],
        ),
        resume=parsed,
        details=Details(notice_period_days=60, current_ctc_lpa=12, relocate=True),
        updated_at=datetime.now(UTC) - timedelta(days=1),
    )


@pytest.fixture
def ai(monkeypatch):
    """What the fake AI suggests, by question label, and the questions it was asked."""

    class FakeAI:
        def __init__(self):
            self.suggestions = {}
            self.asked = []
            self.error = None

        def __call__(self, job, questions, markdown, facts, saved):
            if self.error:
                raise self.error
            self.asked = [question.label for question in questions]
            self.saved = saved
            return {
                q.id: self.suggestions[q.label]
                for q in questions
                if q.label in self.suggestions
            }

    fake = FakeAI()
    monkeypatch.setattr(module, "suggest_answers", fake)
    return fake


def form_with(*questions, company="acorn", location="Pune, India"):
    """A form with questions given as (label, options) or just a label."""
    made = []
    for number, item in enumerate(questions):
        label, options = item if isinstance(item, tuple) else (item, [])
        made.append(
            Question(
                id=f"question_{number}",
                label=label,
                required=True,
                kind="choice" if options else "text",
                options=options,
            )
        )
    job = Job(
        company=company,
        id="1",
        company_name=company.title(),
        title="Engineer",
        location=location,
    )
    return Form(job=job, questions=made)


def answer(question, profile, saved=None, **where):
    """Return the answer to a form's only question."""
    form = form_with(question, **where)
    return prepare(form, profile, "", saved or {}, True)[0]["question_0"]


def after_answering(question, value, profile, **where):
    """Return the saved answers once the user has answered one question."""
    form = form_with(question, **where)
    return remember(form, profile, {"question_0": [value]}, {})


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("LinkedIn Profile", "https://www.linkedin.com/in/asha-rao/"),
        ("Current Company", "Acme"),
        ("What is your current (or most recent) title?", "Engineer"),
        ("Where are you currently located?", "Pune, India"),
        ("Current CTC", "12 LPA"),
        (("What is your notice period?", ["30 days", "60 days"]), "60 days"),
        (("Notice period", ["0-1 months", "2 months", "3 months"]), "2 months"),
        (("Notice period", ["Less than 30 days", "More than 45 days"]), None),
        (
            (
                "Please select the country where you currently reside.",
                ["Italy", "India"],
            ),
            "India",
        ),
    ],
)
def test_known_facts_are_ready_without_ai(profile, ai, question, expected):
    result = answer(question, profile)
    if expected is None:
        expected = "More than 45 days"
    assert (result.values, result.status) == ([expected], "ready")
    assert not ai.asked


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Salary expectations", "18 LPA"),
        ("What are your compensation expectations?", "18 LPA"),
        ("Desired salary", "18 LPA"),
        ("What is your expected annual CTC (in LPA)?", "18 LPA"),
        ("Please share your compensation expectations for this role.", "18 LPA"),
        ("Current compensation", "12 LPA"),
        ("Current Compensation (Yearly)", "12 LPA"),
        ("What is your official notice period?", "60 days"),
        ("How long is your notice period?", "60 days"),
        ("How much notice do you need to give?", "60 days"),
        ("Contact number", "+91 98765 43210"),
        ("Mobile phone", "+91 98765 43210"),
    ],
)
def test_other_wordings_of_known_facts_need_no_ai(profile, ai, label, expected):
    profile.details.expected_ctc_lpa = 18
    result = answer(label, profile)
    assert (result.values, result.status) == ([expected], "ready")
    assert not ai.asked


@pytest.mark.parametrize(
    "label",
    [
        "Are you willing to relocate?",
        "Open to relocation",
        "Are you willing to relocate for this position if required?",
    ],
)
def test_relocation_is_answered_without_ai_but_checked(profile, ai, label):
    result = answer((label, YES_NO), profile)
    assert (result.values, result.status) == (["Yes"], "check")
    profile.details.relocate = None
    assert answer((label, YES_NO), profile).status == "ask"
    assert not ai.asked


@pytest.mark.parametrize(
    "label",
    [
        "Position",
        "Start date",
        "Emergency contact number",
        "Are you willing to relocate to Germany?",
        "Desired monthly salary",
        "Salary expectations in USD",
        "What are your base salary expectations for this role?",
        "What is your current CTC? Expected CTC?",
    ],
)
def test_unclear_wordings_are_not_answered_by_rules(profile, ai, label):
    profile.details.expected_ctc_lpa = 18
    assert answer(label, profile).status == "ask"


def test_fact_that_fits_two_options_is_asked(profile, ai):
    result = answer(("Notice period", ["30-60 days", "60-90 days"]), profile)
    assert result.status == "ask"


@pytest.mark.parametrize(
    "label",
    [
        "Current fixed pay",
        "Current CTC, please mention the split",
        "What is your current monthly salary in USD?",
    ],
)
def test_total_pay_never_answers_other_pay_questions(profile, ai, label):
    ai.suggestions[label] = Suggestion("current_ctc", [])
    assert answer(label, profile).status == "ask"


@pytest.mark.parametrize(
    "label",
    [
        "Will you now or in the future require sponsorship?",
        "Are you legally authorized to work in the country of this job?",
        "Do you have any relatives at Acorn?",
        "Expected salary",
        "Are you a veteran?",
        "Are you at least 18 years of age?",
    ],
)
def test_ai_never_answers_what_only_the_user_knows(profile, ai, label):
    ai.suggestions[label] = Suggestion(None, ["No"])
    assert answer((label, YES_NO), profile).status == "ask"


def test_ai_answers_are_to_be_checked(profile, ai):
    label = "Do you know Python?"
    ai.suggestions[label] = Suggestion(None, ["Yes"])
    assert answer((label, YES_NO), profile).status == "check"
    ai.suggestions["Happy to move?"] = Suggestion("willing_to_relocate", [])
    result = answer(("Happy to move?", ["Yes, I am", "No, I am not"]), profile)
    assert (result.values, result.status) == (["Yes, I am"], "check")


def test_missing_facts_are_asked_not_left_to_the_ai(profile, ai):
    profile.personal.links = []
    ai.suggestions["LinkedIn Profile"] = Suggestion(None, ["LinkedIn"])
    assert answer("LinkedIn Profile", profile).status == "ask"


def test_agreements_are_left_for_the_form(profile, ai):
    for question in (
        ("Privacy Policy", ["Acknowledge"]),
        ("I agree to the terms", YES_NO),
        "Review the NDA and show your agreement by typing your name",
    ):
        assert answer(question, profile).status == "form"
    assert not ai.asked


def test_never_worked_at_a_company_missing_from_the_resume(profile, ai):
    options = ["No", "Yes - I work there now", "Yes - in the past"]
    result = answer(("Have you ever worked for Acorn?", options), profile)
    assert (result.values, result.status) == (["No"], "check")
    # The resume lists a job at Acme.
    question = ("Have you ever worked for Acme?", options)
    assert answer(question, profile, company="acme").status == "ask"


def test_saved_answer_is_used_again_without_ai(profile, ai):
    label = "Current fixed pay"
    saved = after_answering(label, "10 LPA", profile)
    result = answer(label, profile, saved, company="other")
    assert (result.values, result.status) == (["10 LPA"], "ready")
    assert not ai.asked


def test_saved_pay_is_checked_after_the_profile_changes(profile, ai):
    saved = after_answering("Current fixed pay", "10 LPA", profile)
    profile.updated_at = datetime.now(UTC) + timedelta(days=1)
    assert answer("Current fixed pay", profile, saved).status == "check"


def test_answer_about_a_company_stays_with_it(profile, ai):
    question = ("Do you have relatives here, or at Acorn?", YES_NO)
    saved = after_answering(question, "No", profile)
    assert answer(question, profile, saved).values == ["No"]
    assert answer(question, profile, saved, company="other").status == "ask"
    # The other company's wording is not even offered to the AI.
    assert ai.saved == {}


def test_answer_about_work_permission_stays_with_the_country(profile, ai):
    question = ("Are you authorized to work where this job is?", YES_NO)
    saved = after_answering(question, "Yes", profile, location="Bengaluru")
    india = answer(question, profile, saved, company="b", location="Remote - India")
    assert (india.values, india.status) == (["Yes"], "ready")
    for place in ("Berlin, Germany", "Pune, India; London, UK", "Remote"):
        result = answer(question, profile, saved, location=place)
        assert result.status == "ask"


def test_same_question_in_other_words_is_to_be_checked(profile, ai):
    first = ("Do you need a visa?", YES_NO)
    saved = after_answering(first, "No", profile)
    second = "Will you require visa sponsorship?"
    ai.suggestions[second] = Suggestion(next(iter(saved)), [])
    result = answer((second, ["Yes, I will", "No, I won't"]), profile, saved)
    assert (result.values, result.status) == (["No, I won't"], "check")
    assert first[0] in result.note


def test_follow_up_questions_are_not_mixed_up(profile, ai):
    follow_up = "If yes, please explain"
    form = form_with(("Any side jobs?", YES_NO), follow_up)
    values = {"question_0": ["Yes"], "question_1": ["I teach on weekends"]}
    saved = remember(form, profile, values, {})
    other = form_with(("Any awards?", YES_NO), follow_up)
    assert prepare(other, profile, "", saved, True)[0]["question_1"].status == "ask"
    again = prepare(form, profile, "", saved, True)[0]["question_1"]
    assert again.values == ["I teach on weekends"]


def test_profile_answers_are_not_saved_but_changes_are(profile, ai):
    label = "Current Company"
    assert after_answering(label, "Acme", profile) == {}
    saved = after_answering(label, "Acme Ltd", profile)
    result = answer(label, profile, saved)
    assert (result.values, result.status) == (["Acme Ltd"], "check")
    assert "Your profile says: Acme" in result.note
    # Emptying an answer forgets it.
    form = form_with(label)
    assert remember(form, profile, {"question_0": [""]}, saved) == {}


def test_form_still_works_when_the_ai_does_not(profile, ai):
    ai.error = LLMError("Groq's free limit is reached.")
    form = form_with("LinkedIn Profile", "Favourite tool?")
    result, warning = prepare(form, profile, "", {}, True)
    assert [result[q.id].status for q in form.questions] == ["ready", "ask"]
    assert "Groq's free limit is reached." in warning


def test_basic_questions_and_resume(profile, ai):
    names = [("first_name", "text"), ("last_name", "text"), ("resume", "file")]
    form = form_with()
    form.questions = [
        Question(id=id, label=id, required=True, kind=kind) for id, kind in names
    ]
    result, _ = prepare(form, profile, "", {}, True)
    assert result["first_name"].values + result["last_name"].values == ["Asha", "Rao"]
    assert result["resume"].status == "ready"
    result, _ = prepare(form, profile, "", {}, False)
    assert result["resume"].status == "ask"
    assert "Upload your resume" in result["resume"].note


def test_latest_job(profile, ai):
    months = ["January", "June", "July"]
    months = [*months, *"abcdefghi"]
    months[6] = "July"
    ids = {
        "company-name-0": [],
        "start-date-month-0": months,
        "start-date-year-0": [],
        "end-date-year-0": [],
        "current-role-0": ["Current role"],
    }
    form = form_with()
    form.questions = [
        Question(id=id, label=id, required=True, kind="text", options=options)
        for id, options in ids.items()
    ]
    result, _ = prepare(form, profile, "", {}, True)
    assert [result[id].values for id in ids] == [
        ["Acme"],
        ["July"],
        ["2021"],
        [],
        ["Current role"],
    ]
    assert result["end-date-year-0"].status == "optional"


def test_rejects_answers_the_form_does_not_offer():
    form = form_with(("Shift?", YES_NO))
    check_answers(form, {"question_0": ["Yes"]})
    with pytest.raises(ApplyError, match="Choose one of the options"):
        check_answers(form, {"question_0": ["Maybe"]})
    with pytest.raises(ApplyError, match="form has changed"):
        check_answers(form, {"question_9": ["Yes"]})


def test_saved_answers_file(profile, tmp_path):
    path = tmp_path / "data" / "answers.json"
    assert load_answers(path) == {}
    saved = after_answering("Current fixed pay", "10 LPA", profile)
    save_answers(saved, path)
    assert load_answers(path) == saved
    path.write_text("{oops", encoding="utf-8")
    with pytest.raises(ApplyError, match="damaged"):
        load_answers(path)
