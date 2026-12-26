import pytest

from backend.apply import suggest
from backend.apply.greenhouse import Job, Question
from backend.apply.suggest import Suggestion, suggest_answers

JOB = Job(company="acorn", id="1", company_name="Acorn", title="Engineer", location="")
QUESTIONS = [
    Question(id="a", label="Your work?", required=True, kind="long_text"),
    Question(
        id="b", label="Python?", required=True, kind="choice", options=["Yes", "No"]
    ),
]


@pytest.fixture
def ask(monkeypatch, markdown):
    """Ask about QUESTIONS with a fixed AI reply, and return suggestions and prompt."""

    def run(*items):
        prompts = []

        def reply(instructions, text, schema):
            prompts.append(text)
            return schema.model_validate({"items": items})

        monkeypatch.setattr(suggest, "generate_json", reply)
        saved = {"any | visa": "Need a visa?"}
        found = suggest_answers(JOB, QUESTIONS, markdown, ["notice_period"], saved)
        return found, prompts[0]

    return run


def item(question, source=None, answers=(), evidence=()):
    return {
        "question": question,
        "source": source,
        "answers": list(answers),
        "evidence": list(evidence),
    }


def test_links_questions_to_facts_and_saved_answers(ask):
    found, _ = ask(item(1, "notice_period"), item(2, "saved_1"))
    assert found == {
        "a": Suggestion("notice_period", []),
        "b": Suggestion("any | visa", []),
    }


def test_accepts_answers_the_resume_proves(ask):
    line = "Built a hiking map with JavaScript for **2,000 users**."
    text = "I built a hiking map for 2,000 users."
    found, _ = ask(item(1, None, [text], [line]), item(2, None, ["Yes"], ["Python"]))
    assert found["a"].answers == [text]
    assert found["b"].answers == ["Yes"]


@pytest.mark.parametrize(
    "bad",
    [
        item(1, None, ["I led a team."], []),
        item(1, None, ["I led a team."], ["Led a team of ten"]),
        item(1, None, ["I served 9,000 users."], ["Built a hiking map"]),
        item(2, None, ["Maybe"], ["Python"]),
        item(2, "salary"),
        item(7, "notice_period"),
    ],
)
def test_drops_answers_that_are_not_proven(ask, bad):
    assert ask(bad)[0] == {}


def test_hides_contact_details(ask):
    _, prompt = ask()
    assert "Built a hiking map" in prompt
    for private in ("Asha", "asha@example.com", "98765", "linkedin.com/in"):
        assert private not in prompt
