import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.llm.client import LLMError
from backend.profile import build
from backend.profile.build import PROFILE_PATH
from backend.profile.extract import extract_pdf


@pytest.fixture
def client(sent):
    """The API, running in an empty folder with a fake AI."""
    return TestClient(api.app, base_url="http://127.0.0.1")


def upload(client, content=b"%PDF"):
    return client.post("/api/resume", files={"file": ("cv.pdf", content)})


def test_no_profile_yet(client):
    response = client.get("/api/profile")
    assert response.status_code == 200
    assert response.json() is None


def test_upload_saves_profile_and_returns_warnings(client, parsed):
    parsed.skills[0].items.append("Rust")
    result = upload(client).json()
    assert result["warnings"] == ["Not in the resume: Rust"]
    assert result["profile"]["personal"]["name"] == "Asha Rao"
    assert client.get("/api/profile").json() == result["profile"]


def test_update_changes_only_contact_and_details(client):
    profile = upload(client).json()["profile"]
    update = {
        "personal": profile["personal"] | {"phone": "555 0100"},
        "details": {"notice_period_days": 60, "expected_ctc_lpa": 24.5},
        "resume": {"summary": "Changed"},
    }
    saved = client.put("/api/profile", json=update).json()
    assert saved["personal"]["phone"] == "555 0100"
    assert saved["details"]["expected_ctc_lpa"] == 24.5
    assert saved["resume"] == profile["resume"]
    assert client.get("/api/profile").json() == saved


def test_second_upload_keeps_details(client):
    profile = upload(client).json()["profile"]
    details = profile["details"] | {"gender": "Female", "relocate": False}
    client.put(
        "/api/profile", json={"personal": profile["personal"], "details": details}
    )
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
    personal = upload(client).json()["profile"]["personal"]
    before = PROFILE_PATH.read_bytes()
    response = client.put(
        "/api/profile", json={"personal": personal, "details": details}
    )
    assert response.status_code == 422
    assert PROFILE_PATH.read_bytes() == before


def test_update_needs_a_profile(client):
    personal = {"name": None, "email": None, "phone": None, "links": []}
    response = client.put("/api/profile", json={"personal": personal, "details": {}})
    assert response.status_code == 404
    assert response.json()["detail"] == "Upload a resume first."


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
