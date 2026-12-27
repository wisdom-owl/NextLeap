import pytest

from backend.profile import parser
from backend.profile.contact import hide_contact
from backend.profile.parser import find_mismatches, parse_resume


def test_exact_copy_has_no_mismatches(parsed, markdown):
    assert find_mismatches(parsed, hide_contact(markdown).text) == []


def test_flags_invented_text(parsed, markdown):
    parsed.experience[0].title = "Senior Engineer"
    # "Java" must not pass just because "JavaScript" is there.
    parsed.skills[0].items.append("Java")
    assert find_mismatches(parsed, hide_contact(markdown).text) == [
        "Not in the resume: Senior Engineer",
        "Not in the resume: Java",
    ]


def test_flags_changed_number(parsed, markdown):
    parsed.projects[0].highlights = [
        "Built a hiking map with JavaScript for 20,000 users."
    ]
    mismatches = find_mismatches(parsed, hide_contact(markdown).text)
    assert [m.split(":")[0] for m in mismatches] == ["Not in the resume", "Left out"]


def test_flags_missing_bullet(parsed, markdown):
    parsed.experience[0].projects[0].highlights = []
    mismatches = find_mismatches(parsed, hide_contact(markdown).text)
    assert len(mismatches) == 1
    assert mismatches[0].startswith("Left out: Cut invoice errors")


def test_flags_unknown_link(parsed, markdown):
    parsed.projects[0].link = "LINK_9"
    assert find_mismatches(parsed, hide_contact(markdown).text) == [
        "Not in the resume: LINK_9"
    ]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Cut costs by **40%** , fast", "Cut costs by 40%, fast"),
        ("finale ( **top 500** , India).", "finale (top 500, India)."),
        ("Wrote _A Study of X_ .", "Wrote A Study of X."),
        ("**<u>Skills</u>**", "Skills"),
        ("Used C++, .NET and my_module", "Used C++, .NET and my_module"),
        ("LINK_1", "LINK_1"),
        ("On\u2011demand", "On-demand"),
    ],
)
def test_removes_formatting_the_ai_left_in(monkeypatch, parsed, answer, expected):
    parsed.achievements = [answer]
    monkeypatch.setattr(parser, "generate_json", lambda *args, **options: parsed)
    assert parse_resume("").achievements == [expected]


def test_ignores_separators_around_a_bullet(parsed, markdown):
    parsed.projects[0].context = "Pune Open Data Day"
    text = hide_contact(markdown + "\n- | Pune Open Data Day |\n").text
    assert find_mismatches(parsed, text) == []
