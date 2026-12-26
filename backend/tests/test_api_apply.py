import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.apply.filler import Result
from backend.apply.greenhouse import ApplyError, _parse_form
from backend.apply.saved import ANSWERS_PATH
from backend.tests.test_filler import PRACTICE


@pytest.fixture
def client(sent, monkeypatch):
    """The API with the practice form, a fake window, and no AI."""
    form = _parse_form("practice", "1", PRACTICE.read_text(encoding="utf-8"))
    monkeypatch.setattr(api, "find_job", lambda link: ("practice", "1"))
    monkeypatch.setattr(api, "read_form", lambda company, job_id: form)
    monkeypatch.setattr("backend.apply.answers.suggest_answers", lambda *args: {})
    client = TestClient(api.app, base_url="http://127.0.0.1")
    client.tasks = []

    def open_form(task):
        client.tasks.append(task)
        return Result(filled=1)

    monkeypatch.setattr(api, "open_filled_form", open_form)
    return client


def upload(client):
    client.post("/api/resume", files={"file": ("cv.pdf", b"%PDF")})


def read(client):
    return client.post("/api/applications/read", json={"link": "x"})


def with_status(response, status):
    return [q["label"] for q in response.json()["questions"] if q["status"] == status]


def test_second_time_asks_nothing(client):
    upload(client)
    first = read(client)
    asked = with_status(first, "ask")
    assert asked == [
        "What is your notice period?",
        "Current fixed pay",
        "Current variable pay",
        "Which of these would you bring to a desert island?",
    ]
    answers = {
        q["id"]: q["values"]
        for q in first.json()["questions"]
        if q["status"] != "form" and q["kind"] != "file"
    }
    answers |= {
        "question_2": ["60 days"],
        "question_3": ["10"],
        "question_4": ["2"],
        "question_5[]": ["A map"],
    }
    body = {"company": "practice", "job_id": "1", "answers": answers}
    result = client.post("/api/applications/fill", json=body)
    assert result.json() == {"filled": 1, "problems": [], "error": ""}
    task = client.tasks[0]
    assert task.resume.read_bytes() == b"%PDF"
    assert task.resume_name == "Asha_Rao_Resume.pdf"
    assert task.answers["question_3"] == ["10"]
    assert with_status(read(client), "ask") == []


def test_wrong_option_opens_and_saves_nothing(client):
    upload(client)
    answers = {"question_2": ["Tomorrow"]}
    body = {"company": "practice", "job_id": "1", "answers": answers}
    response = client.post("/api/applications/fill", json=body)
    assert response.status_code == 422
    assert not client.tasks
    assert not ANSWERS_PATH.exists()


def test_needs_a_profile_and_explains_bad_links(client, monkeypatch):
    assert read(client).status_code == 404
    upload(client)

    def fail(link):
        raise ApplyError("This job isn't open anymore.")

    monkeypatch.setattr(api, "find_job", fail)
    response = read(client)
    assert response.status_code == 422
    assert response.json()["detail"] == "This job isn't open anymore."
