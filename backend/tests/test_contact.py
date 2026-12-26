import pytest

from backend.profile.contact import hide_contact


def test_hides_every_contact_detail(markdown):
    hidden = hide_contact(markdown)
    for private in ("Asha", "asha", "98765", "linkedin.com", "github.com"):
        assert private not in hidden.text
    assert "Acme" in hidden.text


def test_keeps_values_and_restores_text(markdown):
    hidden = hide_contact(markdown)
    assert hidden.first("NAME") == "Asha Rao"
    assert hidden.first("EMAIL") == "asha@example.com"
    assert hidden.first("PHONE") == "+91 98765 43210"
    assert list(hidden.all("LINK").values()) == [
        "https://www.linkedin.com/in/asha-rao/",
        "https://github.com/asha/trails",
    ]
    assert hidden.restore("NAME_1 at LINK_2") == (
        "Asha Rao at https://github.com/asha/trails"
    )


@pytest.mark.parametrize(
    "link",
    [
        "github.com/asha",
        "www.asha.dev",
        "https://example.com/a_(b)",
        "https://example.com/a-b?c=1",
    ],
)
def test_hides_whole_link(link):
    hidden = hide_contact(f"See {link}, or [this]({link}).")
    assert hidden.text == "See LINK_1, or [this](LINK_1)."
    assert hidden.first("LINK") == link


def test_numbers_more_than_nine_links_correctly():
    hidden = hide_contact(" ".join(f"https://example.com/{n}" for n in range(1, 12)))
    assert hidden.restore("LINK_1 LINK_11") == (
        "https://example.com/1 https://example.com/11"
    )


@pytest.mark.parametrize(
    "text", ["2019 - 2023", "2019-2020", "3,900 sensors", "CGPA 9.19/10"]
)
def test_ordinary_numbers_are_not_phones(text):
    assert hide_contact(text).text == text


@pytest.mark.parametrize(
    "text", ["Asha Rao\nEngineer", "# Resume\nAsha Rao", "## Experience"]
)
def test_name_is_not_guessed(text):
    assert hide_contact(text).first("NAME") is None


@pytest.mark.parametrize("title", ["Experience", "Work Experience", "SKILLS:"])
def test_section_title_is_not_a_name(title):
    hidden = hide_contact(f"Pune, India\n\n# **{title}**\n\nAcme")

    assert hidden.first("NAME") is None
    assert title in hidden.text


def test_name_in_bold_above_the_first_section_is_hidden():
    hidden = hide_contact("Pune | GitHub **Asha Rao**\n\n# **Experience**\n\nAsha Rao")

    assert hidden.first("NAME") == "Asha Rao"
    assert "Asha" not in hidden.text


def test_other_bold_text_is_not_a_name():
    hidden = hide_contact("**Python developer, Pune**\n\n# **Experience**")

    assert hidden.first("NAME") is None
