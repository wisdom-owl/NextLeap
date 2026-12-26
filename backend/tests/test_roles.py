import pytest

from backend.llm.client import LLMError
from backend.profile import roles
from backend.profile.roles import merge_roles, suggest_roles
from backend.profile.schema import Role, Search

MAP_LINE = "Built a hiking map with JavaScript for 2,000 users."


@pytest.fixture
def answer(monkeypatch):
    """Set the fake AI's answer, and record the text it is sent."""

    def _answer(*suggestions):
        texts = []

        def fake(instructions, text, schema):
            texts.append(text)
            return schema.model_validate(
                {
                    "roles": [
                        {"title": t, "similar_titles": ["Developer"], "evidence": e}
                        for t, e in suggestions
                    ]
                }
            )

        monkeypatch.setattr(roles, "generate_json", fake)
        return texts

    return _answer


def role(title, added_by="resume", similar=()):
    return Role(title=title, similar_titles=similar, added_by=added_by)


def titles(search):
    return [role.title for role in search.roles]


def test_keeps_only_real_evidence(answer, markdown):
    answer(
        ("Web Developer", [MAP_LINE, "Led a team of 50."]),
        ("Chef", ["Cooked for 200 guests."]),
        ("Pilot", [""]),
    )
    assert suggest_roles(markdown) == [
        Role(
            title="Web Developer",
            similar_titles=["Developer"],
            evidence=[MAP_LINE],
            added_by="resume",
        )
    ]


def test_evidence_has_no_markdown(answer, markdown):
    answer(("Web Developer", [MAP_LINE.replace("2,000 users", "**2,000 users**")]))
    assert suggest_roles(markdown)[0].evidence == [MAP_LINE]


def test_nothing_backed_by_the_resume(answer, markdown):
    answer(("Chef", ["Cooked for 200 guests."]))
    with pytest.raises(LLMError, match="no roles backed"):
        suggest_roles(markdown)


def test_ai_never_sees_contact_details(answer, markdown):
    texts = answer(("Web Developer", [MAP_LINE]))
    suggest_roles(markdown)
    for private in ("Asha", "asha", "98765", "linkedin.com", "github.com"):
        assert private not in texts[0]


def test_merge_respects_the_users_changes():
    search = Search(
        roles=[role("Old idea"), role("Data Engineer", "you")], removed=["Tester"]
    )
    suggested = [
        role("Web Developer"),
        role("web  developer"),
        role("data engineer"),
        role("TESTER"),
    ]
    merged = merge_roles(search, suggested, None)
    assert titles(merged) == ["Data Engineer", "Web Developer"]
    assert merged.removed == ["Tester"]


def test_merge_lists_each_title_once():
    search = Search(roles=[role("Tester", "you")], removed=["Web Designer"])
    suggested = [
        role("Web Developer", similar=["App Developer", "Web Designer", "Coder"]),
        role("App Developer", similar=["coder", "Front-End Developer", "tester"]),
        role("Writer", similar=["Front end developer"]),
    ]
    merged = merge_roles(search, suggested, None)
    assert {r.title: r.similar_titles for r in merged.roles} == {
        "Tester": [],
        "Web Developer": ["Coder"],
        "App Developer": ["Front-End Developer"],
        "Writer": [],
    }
