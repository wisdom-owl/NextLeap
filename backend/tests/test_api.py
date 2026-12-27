import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.llm.client import LLMError
from backend.profile import build
from backend.profile.build import PROFILE_PATH
from backend.profile.extract import extract_pdf
from backend.profile.schema import Rating, Role


@pytest.fixture
def client(sent):
    """The API, running in an empty folder with a fake AI."""
    return TestClient(api.app, base_url="http://127.0.0.1")


def upload(client, content=b"%PDF"):
    return client.post("/api/resume", files={"file": ("cv.pdf", content)})


def put(client, profile, **changes):
    parts = {key: profile[key] for key in ("personal", "details", "search")}
    return client.put("/api/profile", json=parts | changes)


def test_no_profile_yet(client):
    response = client.get("/api/profile")
    assert response.status_code == 200
    assert response.json() is None


def test_upload_saves_profile_and_returns_warnings(client, parsed):
    parsed.skills[0].items.append("Rust")
    result = upload(client).json()
    assert result["warnings"] == ["Not in the resume: Rust"]
    assert result["profile"]["personal"]["name"] == "Asha Rao"
    assert result["profile"]["resume_name"] == "cv.pdf"
    assert client.get("/api/profile").json() == result["profile"]


def test_update_changes_everything_but_the_resume(client):
    profile = upload(client).json()["profile"]
    role = {"title": "Engineer", "added_by": "you"}
    saved = put(
        client,
        profile,
        personal=profile["personal"] | {"phone": "555 0100"},
        details={"notice_period_days": 60, "expected_ctc_lpa": 24.5},
        search={"roles": [role]},
        resume={"summary": "Changed"},
    ).json()
    assert saved["personal"]["phone"] == "555 0100"
    assert saved["details"]["expected_ctc_lpa"] == 24.5
    assert saved["search"]["roles"][0]["title"] == "Engineer"
    assert saved["resume"] == profile["resume"]
    assert client.get("/api/profile").json() == saved


def test_details_to_copy(client):
    assert client.get("/api/profile/details").status_code == 404
    upload(client)
    groups = client.get("/api/profile/details").json()
    assert groups[0]["title"] == "Contact"


def test_second_upload_keeps_details(client):
    profile = upload(client).json()["profile"]
    details = profile["details"] | {"gender": "Female", "relocate": False}
    put(client, profile, details=details)
    assert upload(client).json()["profile"]["details"] == details


@pytest.mark.parametrize(
    "details",
    [
        {"notice_period_days": -1},
        {"notice_period_days": 1.5},
        {"expected_ctc_lpa": -2},
        {"gender": "x"},
    ],
)
def test_update_rejects_invalid_details(client, details):
    profile = upload(client).json()["profile"]
    before = PROFILE_PATH.read_bytes()
    assert put(client, profile, details=details).status_code == 422
    assert PROFILE_PATH.read_bytes() == before


def test_update_needs_a_profile(client):
    personal = {"name": None, "email": None, "phone": None, "links": []}
    empty = {"personal": personal, "details": {}, "search": {}}
    for response in (put(client, empty), client.post("/api/roles/suggest")):
        assert response.status_code == 404
        assert response.json()["detail"] == "Upload a resume first."


def test_update_cannot_forget_the_roles(client):
    profile = upload(client).json()["profile"]
    del profile["search"]
    assert client.put("/api/profile", json=profile).status_code == 422


def fake_rate(text, roles):
    rating = Rating(level="Good", has=["Python"], missing=["Rust"])
    return [role.model_copy(update={"rating": rating}) for role in roles]


def test_rates_a_role_without_saving_it(client, monkeypatch):
    monkeypatch.setattr(api, "rate_roles", fake_rate)
    assert client.post("/api/roles/rate", json={"title": "Cook"}).status_code == 404
    profile = upload(client).json()["profile"]
    rated = client.post("/api/roles/rate", json={"title": " Cook "}).json()
    assert (rated["title"], rated["added_by"]) == ("Cook", "you")
    assert rated["rating"]["missing"] == ["Rust"]
    assert client.get("/api/profile").json() == profile
    assert client.post("/api/roles/rate", json={"title": " "}).status_code == 422


def test_suggest_saves_roles_for_this_resume(client, monkeypatch, markdown):
    profile = upload(client).json()["profile"]
    seen = []

    def fake_suggest(text):
        seen.append(text)
        return [Role(title="Engineer", evidence=["Python"], added_by="resume")]

    monkeypatch.setattr(api, "suggest_roles", fake_suggest)
    monkeypatch.setattr(api, "rate_roles", fake_rate)
    result = client.post("/api/roles/suggest").json()
    assert seen == [markdown]
    assert result["search"]["roles"][0]["title"] == "Engineer"
    assert result["search"]["roles"][0]["rating"]["level"] == "Good"
    assert result["search"]["suggested_from"] == profile["resume_updated_at"]
    assert client.get("/api/profile").json() == result
    # A new resume makes the suggestions out of date, but keeps them.
    newer = upload(client).json()["profile"]
    assert newer["search"] == result["search"]
    assert newer["resume_updated_at"] != newer["search"]["suggested_from"]


def test_suggest_explains_missing_resume_text(client):
    upload(client)
    build.MARKDOWN_PATH.unlink()
    response = client.post("/api/roles/suggest")
    assert response.status_code == 500
    assert "Upload your resume again" in response.json()["detail"]


def test_experience_is_shown_but_not_saved(client):
    assert upload(client).json()["profile"]["experience_months"] > 0
    assert "experience_months" not in PROFILE_PATH.read_text(encoding="utf-8")


def test_upload_rejects_large_file(client, sent):
    response = upload(client, b"x" * (api.MAX_UPLOAD_BYTES + 1))
    assert response.status_code == 413
    assert "5 MB" in response.json()["detail"]
    assert not sent


def test_upload_rejects_file_that_is_not_a_pdf(client, monkeypatch, sent):
    monkeypatch.setattr(build, "extract_pdf", extract_pdf)
    response = upload(client, b"just some text")
    assert response.status_code == 422
    assert "not a readable PDF" in response.json()["detail"]
    assert not sent


def test_shows_ai_errors(client, monkeypatch):
    def fail(text):
        raise LLMError("Groq's free limit is reached.")

    monkeypatch.setattr(build, "parse_resume", fail)
    response = upload(client)
    assert response.status_code == 502
    assert response.json()["detail"] == "Groq's free limit is reached."
    assert not PROFILE_PATH.exists()


def test_shows_damaged_profile_error(client):
    PROFILE_PATH.parent.mkdir()
    PROFILE_PATH.write_text("{oops", encoding="utf-8")
    response = client.get("/api/profile")
    assert response.status_code == 500
    assert "damaged" in response.json()["detail"]


@pytest.mark.parametrize("origin", ["https://evil.example", "null"])
def test_rejects_other_websites(client, sent, origin):
    response = client.post(
        "/api/resume", files={"file": b"%PDF"}, headers={"Origin": origin}
    )
    assert response.status_code == 403
    assert not sent


def test_accepts_own_pages(client):
    for origin in ("http://127.0.0.1:8000", "http://localhost:5173"):
        response = client.get("/api/profile", headers={"Origin": origin})
        assert response.status_code == 200


def test_rejects_other_host_names(client):
    response = client.get("/api/profile", headers={"Host": "evil.example"})
    assert response.status_code == 400
