from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.applications.store import Application, add_application
from backend.apply import greenhouse, session
from backend.apply.filler import Result
from backend.apply.forms import ApplyError, Posting
from backend.apply.greenhouse import parse_form
from backend.apply.saved import ANSWERS_PATH
from backend.jobs import search as jobs
from backend.tests.test_filler import PRACTICE


@pytest.fixture
def client(sent, monkeypatch):
    """The API with the practice form, a fake window, and no AI."""
    form = parse_form("practice", "1", PRACTICE.read_text(encoding="utf-8"))
    monkeypatch.setattr(api, "find_job", lambda link: ("greenhouse", "practice", "1"))
    monkeypatch.setattr(greenhouse, "read_form", lambda company, job_id: form)
    monkeypatch.setattr("backend.apply.answers.suggest_answers", lambda *args: {})
    client = TestClient(api.app, base_url="http://127.0.0.1")
    client.tasks = []

    def open_form(task):
        client.tasks.append(task)
        return Result(filled=1)

    monkeypatch.setattr(session, "open_filled_form", open_form)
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


def applied_to(job_id, title):
    add_application(
        Application(
            company="practice",
            job_id=job_id,
            company_name="Practice Co",
            title=title,
            location="Pune",
            url="https://example.com",
            status="applied",
            date=datetime.now(UTC),
        )
    )


def test_reply_of_a_company(client):
    applied_to("1", "Backend Engineer")
    url = "/api/applications/practice/1/reply"
    saved = client.put(url, json={"reply": "interview"}).json()
    assert saved["applications"][0]["reply"] == "interview"
    assert saved["replies"] == []
    assert client.put(url, json={"reply": "maybe"}).status_code == 422
    for number in range(2, 11):
        applied_to(str(number), "Backend Engineer")
    groups = client.get("/api/applications").json()["replies"]
    assert groups[0]["counts"][0]["interviews"] == 1


def test_stops_repeats_before_reading_the_form(client, monkeypatch):
    upload(client)
    applied_to("1", "Backend Engineer")
    monkeypatch.setattr(greenhouse, "read_form", None)
    for path in ("read", "fill"):
        body = {"link": "x", "company": "practice", "job_id": "1", "answers": {}}
        body["anyway"] = True
        response = client.post(f"/api/applications/{path}", json=body)
        assert response.status_code == 409
        assert response.json()["can_continue"] is False


def test_early_application_needs_a_decision(client):
    upload(client)
    applied_to("7", "Data Analyst")
    response = read(client)
    assert response.status_code == 409
    assert response.json()["can_continue"] is True
    assert "Practice Co" in response.json()["detail"]
    body = {"link": "x", "anyway": True}
    assert client.post("/api/applications/read", json=body).status_code == 200


def test_list_status_limits_and_excel(client):
    applied_to("7", "Data Analyst")
    url = "/api/applications"
    changed = client.put(f"{url}/practice/7", json={"status": "not_submitted"})
    assert changed.json()["applications"][0]["status"] == "not_submitted"
    assert client.put(f"{url}/practice/7", json={"status": "open"}).status_code == 422
    limits = {"same_role_days": 45, "other_role_days": 10}
    assert client.put(f"{url}/limits", json=limits).json()["limits"] == limits
    assert client.get(url).json()["limits"] == limits
    excel = client.get(f"{url}/excel")
    assert excel.content.startswith(b"PK")
    assert "applications.xlsx" in excel.headers["content-disposition"]


def test_jobs(client, monkeypatch):
    url = "/api/jobs"
    assert client.get(url).status_code == 404
    upload(client)
    assert client.get(url).json()["searched_at"] is None
    response = client.post(f"{url}/find")
    assert response.status_code == 422
    assert "Suggest roles" in response.json()["detail"]

    profile = client.get("/api/profile").json()
    profile["search"]["roles"] = [{"title": "Data Engineer", "added_by": "you"}]
    client.put("/api/profile", json=profile)
    posting = Posting(
        company="acorn",
        id="7",
        company_name="Acorn",
        title="Data Engineer",
        location="Pune",
        posted=datetime.now(UTC),
    )
    monkeypatch.setattr(greenhouse, "list_jobs", lambda company: [posting])
    monkeypatch.setattr(greenhouse, "read_description", lambda *job: "Python")
    monkeypatch.setattr(
        jobs, "all_companies", lambda search: [jobs.Company(id="acorn", name="Acorn")]
    )
    found = client.post(f"{url}/find").json()
    assert found["jobs"][0]["skills"] == ["Python"]
    assert found["outdated"] is False
    client.put("/api/profile", json=profile)
    assert client.get(url).json()["outdated"] is True

    hidden = client.put(f"{url}/hidden/acorn/7").json()
    assert (hidden["jobs"], hidden["hidden"]) == ([], 1)
    assert len(client.delete(f"{url}/hidden").json()["jobs"]) == 1


def test_companies(client, monkeypatch):
    upload(client)
    monkeypatch.setattr(greenhouse, "list_jobs", lambda company: [])
    names = {"names": ["Nowhere"]}
    looked_up = client.post("/api/companies/look-up", json=names).json()
    assert looked_up[0]["company"] is None
    before = client.get("/api/jobs").json()["companies"]
    new = [{"id": "cedar", "name": "Cedar"}]
    after = client.post("/api/companies", json=new).json()
    assert after["companies"] == before + 1
