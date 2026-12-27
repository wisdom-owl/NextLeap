import pytest

from backend.llm.client import LLMError
from backend.profile import roles as roles_module
from backend.profile.roles import merge_roles, rate_roles, suggest_roles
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

        monkeypatch.setattr(roles_module, "generate_json", fake)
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


@pytest.fixture
def rate(monkeypatch, markdown):
    """Rate roles with a fake AI that knows their skills and what it finds."""
    sent = []

    def _rate(skills, found=(), roles=None):
        def fake(instructions, text, schema):
            sent.append(text)
            if "matches" in schema.model_fields:
                matches = [{"number": n, "found": words} for n, words in found]
                return schema.model_validate({"matches": matches})
            names = [
                {"name": name, "written_as": list(terms)}
                for name, terms in skills.items()
            ]
            return schema.model_validate(
                {
                    "roles": [
                        {"title": t, "similar_titles": ["Coder", t], "skills": names}
                        for t in text.splitlines()
                    ]
                }
            )

        monkeypatch.setattr(roles_module, "generate_json", fake)
        return rate_roles(markdown, roles or [role("Web Developer", "you")])

    _rate.sent = sent
    return _rate


def test_rating_counts_the_skills_in_the_resume(rate):
    skills = {"Python": [], "Scripting": ["TypeScript", "JavaScript"], "Rust": []}
    [rated] = rate(skills)
    assert rated.rating.has == ["Python", "Scripting (JavaScript)"]
    assert rated.rating.missing == ["Rust"]
    assert rated.similar_titles == ["Coder"]


@pytest.mark.parametrize(
    ("skills", "level"),
    [
        (["Python", "C++", "JavaScript", "Rust"], "Strong"),
        (["Python", "C++", "Rust", "Go"], "Good"),
        (["Python", "Rust", "Go", "Java"], "Partial"),
        (["Rust", "Go", "Java", "Python"], "Weak"),
        # The most important skill is missing.
        (["Rust", "Python", "C++", "JavaScript"], "Weak"),
    ],
)
def test_levels(rate, skills, level):
    assert rate(dict.fromkeys(skills, ()))[0].rating.level == level


def test_work_in_the_resume_counts_without_the_first_skill(rate):
    suggested = role("Web Developer").model_copy(update={"evidence": [MAP_LINE]})
    skills = dict.fromkeys(["Rust", "Python", "C++", "JavaScript"], ())
    assert rate(skills, roles=[suggested])[0].rating.level == "Good"


def test_second_look_needs_words_that_are_in_the_resume(rate):
    skills = {"Python": [], "Maps": ["GIS"], "CSS": [], "Rust": []}
    found = [(1, "hiking map"), (2, "Wrote CSS for a shop"), (3, " "), (9, "Python")]
    [rated] = rate(skills, found)
    assert rated.rating.has == ["Python", "Maps (hiking map)"]
    assert rated.rating.missing == ["CSS", "Rust"]


def test_single_letters_are_not_found_in_other_names(rate):
    [rated] = rate({"Python": [], "C": ["C"], "Microsoft": ["C#"]})
    assert rated.rating.missing == ["C", "Microsoft"]


def test_no_second_look_when_everything_is_found(rate):
    rate({"Python": []})
    assert rate.sent == ["Web Developer"]


def test_ai_lists_skills_without_the_resume_or_contact_details(rate):
    rate({"Rust": []})
    titles, resume = rate.sent
    assert titles == "Web Developer"
    for private in ("Asha", "asha", "98765", "linkedin.com", "github.com"):
        assert private not in resume


def test_rating_keeps_similar_titles_and_asks_in_groups(rate):
    roles = [role(f"Job {n}", similar=["Old"]) for n in range(7)]
    rated = rate({"Python": []}, roles=roles)
    assert [r.title for r in rated] == [r.title for r in roles]
    assert rated[0].similar_titles == ["Old"]
    assert len(rate.sent) == 2


def test_says_which_role_was_not_rated(rate):
    with pytest.raises(LLMError, match="couldn't rate Web Developer"):
        rate({})


def test_a_skill_of_several_roles_is_looked_up_once(rate):
    rated = rate({"Maps": ["GIS"]}, [(1, "hiking map")], [role("One"), role("Two")])
    assert [r.rating.has for r in rated] == [["Maps (hiking map)"]] * 2
    assert rate.sent[1].endswith("Skills:\n1. Maps, such as GIS")
