import json

import pytest

from backend.llm.client import LLMError
from backend.profile import build
from backend.profile.build import PROFILE_PATH, build_profile, load_profile, main
from backend.profile.schema import Details


@pytest.fixture
def sent(monkeypatch, tmp_path, markdown, parsed):
    """Run in an empty folder with a fake AI, and record the text it is sent."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(build, "extract_pdf", lambda path: markdown)
    texts = []

    def fake_parse(text):
        texts.append(text)
        return parsed

    monkeypatch.setattr(build, "parse_resume", fake_parse)
    return texts


def test_ai_never_sees_contact_details(sent, markdown):
    build_profile(markdown, Details())
    for private in ("Asha", "asha", "98765", "linkedin.com", "github.com"):
        assert private not in sent[0]


def test_links_go_back_where_they_belong(sent, markdown):
    profile, warnings = build_profile(markdown, Details())
    assert profile.personal.name == "Asha Rao"
    assert profile.personal.links == ["https://www.linkedin.com/in/asha-rao/"]
    assert profile.resume.projects[0].link == "https://github.com/asha/trails"
    assert warnings == []


def test_warns_when_name_is_missing(sent, markdown):
    profile, warnings = build_profile(markdown.replace("# **Asha Rao**", ""), Details())
    assert profile.personal.name is None
    assert "name was not found" in warnings[0]


def test_command_saves_profile_and_shows_warnings(sent, parsed, capsys):
    parsed.skills[0].items.append("Rust")
    assert main(["resume.pdf"]) == 0
    saved = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    assert saved["resume"]["experience"][0]["company"] == "Acme"
    assert saved["details"]["expected_ctc"] is None
    assert "Not in the resume: Rust" in capsys.readouterr().out


def test_second_run_keeps_details(sent, parsed):
    main(["resume.pdf"])
    profile = load_profile(PROFILE_PATH)
    profile.details.notice_period = "60 days"
    build.save_profile(profile, PROFILE_PATH)

    parsed.experience[0].company = "Globex"
    main(["resume.pdf"])
    profile = load_profile(PROFILE_PATH)
    assert profile.details.notice_period == "60 days"
    assert profile.resume.experience[0].company == "Globex"


def test_failed_run_keeps_old_profile(sent, monkeypatch, capsys):
    main(["resume.pdf"])
    before = PROFILE_PATH.read_bytes()

    def fail(text):
        raise LLMError("Groq's free limit is reached.")

    monkeypatch.setattr(build, "parse_resume", fail)
    assert main(["resume.pdf"]) == 1
    assert "free limit" in capsys.readouterr().err
    assert PROFILE_PATH.read_bytes() == before


def test_damaged_profile_is_not_overwritten(sent, capsys):
    PROFILE_PATH.parent.mkdir()
    PROFILE_PATH.write_text("{oops", encoding="utf-8")
    assert main(["resume.pdf"]) == 1
    assert "damaged" in capsys.readouterr().err
    assert PROFILE_PATH.read_text(encoding="utf-8") == "{oops"
    assert not sent
