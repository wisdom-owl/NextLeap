"""Prepare and review a batch of practice jobs, with a fake AI and fake windows."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.applications import store as applications
from backend.applications.store import Application, add_open, close_window
from backend.apply import greenhouse, session
from backend.apply.filler import Result
from backend.apply.forms import ApplyError, Form, Job, Question
from backend.apply.suggest import Suggestion
from backend.batch import prepare
from backend.batch.store import change_batch
from backend.jobs import search
from backend.jobs.search import FoundJob
from backend.llm.client import LLMLimitError

NOTICE = Question(
    id="question_1", label="Notice period?", required=True, kind="text", field="1"
)
WHY = Question(
    id="question_2",
    label="Why do you want to join us?",
    required=True,
    kind="text",
    field="2",
)


class World:
    """The practice forms by company, and what NextLeap did with them."""

    def __init__(self):
        self.questions = {name: [NOTICE] for name in ("acorn", "birch", "cedar")}
        self.ai_error = None
        self.tasks = []
        self.open = set()

    def close(self, company, status):
        self.open.discard((company, "1"))
        close_window(company, "1", status)


@pytest.fixture
def world(monkeypatch):
    world = World()

    def read_form(company, job_id):
        if company not in world.questions:
            raise ApplyError("This job isn't open anymore.")
        job = Job(
            company=company,
            id=job_id,
            company_name=company.title(),
            title="Engineer",
            location="Pune, India",
        )
        return Form(job=job, questions=world.questions[company])

    def suggest(*args):
        if world.ai_error:
            raise world.ai_error
        return {}

    def open_window(task):
        job = task.form.job
        world.tasks.append(task)
        world.open.add((job.company, job.id))
        add_open(
            Application(
                company=job.company,
                job_id=job.id,
                company_name=job.company_name,
                title=job.title,
                location=job.location,
                url=task.url,
                date=datetime.now(UTC),
            )
        )
        return Result(filled=1)

    monkeypatch.setattr(greenhouse, "read_form", read_form)
    monkeypatch.setattr("backend.apply.answers.suggest_answers", suggest)
    monkeypatch.setattr(session, "open_filled_form", open_window)
    monkeypatch.setattr(
        applications, "is_window_open", lambda *key: tuple(key) in world.open
    )
    return world


@pytest.fixture
def client(sent, world):
    client = TestClient(api.app, base_url="http://127.0.0.1")
    client.post("/api/resume", files={"file": ("cv.pdf", b"%PDF")})
    with search.change_search() as saved:
        saved.jobs = [
            FoundJob(
                company=company,
                id="1",
                company_name=company.title(),
                title="Engineer",
                location="Pune, India",
                posted=datetime.now(UTC),
            )
            for company in world.questions
        ]
    return client


def add(client, *companies):
    keys = [{"company": company, "id": "1"} for company in companies]
    return client.post("/api/batch", json=keys)


def work(step=prepare.prepare_next):
    while step():
        pass


def view(client):
    return client.get("/api/batch").json()


def statuses(client):
    return [item["status"] for item in view(client)["items"]]


def answer(client, *texts):
    """Answer the questions in the order they are shown."""
    shown = view(client)["questions"]
    answers = [
        {"places": entry["places"], "values": [text]}
        for entry, text in zip(shown, texts, strict=True)
    ]
    return client.put("/api/batch/answers", json=answers)


def review(client, reviewing=True):
    client.put("/api/batch/reviewing", json={"reviewing": reviewing})


def change(client, company, action):
    return client.put(f"/api/batch/{company}/1/{action}")


def test_reviews_one_form_after_another(client, world):
    add(client, "acorn", "birch", "cedar")
    assert statuses(client) == ["waiting"] * 3
    work()
    assert statuses(client) == ["needs_you"] * 3
    # Asked once for all three.
    [question] = view(client)["questions"]
    assert question["companies"] == ["Acorn", "Birch", "Cedar"]
    answer(client, "60 days")
    assert statuses(client) == ["ready"] * 3

    # Nothing opens before the user says so, and then only one at a time.
    work(prepare.open_next)
    assert world.tasks == []
    review(client)
    for _ in range(3):
        prepare.open_next()
    assert statuses(client) == ["open", "ready", "ready"]
    assert world.tasks[0].answers["question_1"] == ["60 days"]

    applications.confirm_applied("acorn", "1")
    work(prepare.open_next)
    assert statuses(client) == ["applied", "open", "ready"]
    world.close("birch", "not_submitted")
    work(prepare.open_next)
    assert statuses(client) == ["applied", "not_submitted", "open"]
    world.close("cedar", "unsure")
    work(prepare.open_next)
    assert statuses(client) == ["applied", "not_submitted", "unsure"]
    assert view(client)["reviewing"] is False
    assert len(world.tasks) == 3

    # Later, the user opens the closed one again.
    change(client, "birch", "open")
    work(prepare.open_next)
    assert statuses(client)[1] == "open"


def test_companies_get_their_own_answers(client, world):
    world.questions = {"acorn": [NOTICE, WHY], "birch": [NOTICE, WHY]}
    add(client, "acorn", "birch")
    work()
    shown = view(client)["questions"]
    assert [entry["companies"] for entry in shown] == [
        ["Acorn", "Birch"],
        ["Acorn"],
        ["Birch"],
    ]
    # A form prepared later gets the shared answer, but not the other one.
    answer(client, "60 days", "For acorns", "For birches")
    world.questions["cedar"] = [NOTICE, WHY]
    add(client, "cedar")
    work()
    [question] = view(client)["questions"][-1:]
    assert view(client)["questions"][0]["values"] == ["60 days"]
    assert (question["companies"], question["values"]) == (["Cedar"], [])
    assert statuses(client) == ["ready", "ready", "needs_you"]


def test_same_words_with_other_options_are_asked_apart(client, world):
    world.questions["cedar"] = [NOTICE.model_copy(update={"kind": "long_text"})]
    choice = {"kind": "choice", "options": ["30 days", "60 days"]}
    world.questions["birch"] = [NOTICE.model_copy(update=choice)]
    add(client, "acorn", "birch", "cedar")
    work()
    shown = view(client)["questions"]
    assert [entry["companies"] for entry in shown] == [["Acorn", "Cedar"], ["Birch"]]
    response = answer(client, "anything", "anything")
    assert response.status_code == 422
    assert "Choose one of the options" in response.json()["detail"]


def test_forms_share_what_the_ai_recognised(client, world, monkeypatch):
    editor = NOTICE.model_copy(update={"label": "Which editor do you use?"})
    world.questions = {name: [editor] for name in ("acorn", "birch", "cedar")}

    def suggest(job, *args):
        found = {"question_1": Suggestion(None, ["Vim"])}
        return found if job.company == "birch" else {}

    monkeypatch.setattr("backend.apply.answers.suggest_answers", suggest)
    add(client, "acorn", "birch", "cedar")
    work()
    assert view(client)["questions"] == []
    [draft] = view(client)["checks"]
    assert (draft["values"], len(draft["places"])) == (["Vim"], 3)
    client.put(
        "/api/batch/answers", json=[{"places": draft["places"], "values": ["Emacs"]}]
    )
    assert view(client)["checks"][0]["values"] == ["Emacs"]


def test_waits_for_the_ai_limit_and_continues(client, world):
    other = NOTICE.model_copy(update={"label": "Which editor do you use?"})
    world.questions["acorn"] = [other]
    add(client, "acorn")
    world.ai_error = LLMLimitError(30)
    work()
    assert statuses(client) == ["waiting"]
    assert view(client)["ai_from"]
    world.ai_error = None
    work()
    assert statuses(client) == ["waiting"]
    with change_batch() as batch:
        batch.ai_from = datetime.now(UTC) - timedelta(seconds=1)
    work()
    assert statuses(client) == ["needs_you"]
    assert view(client)["ai_from"] is None


def test_goes_on_without_ai_when_the_day_is_used_up(client, world):
    other = NOTICE.model_copy(update={"label": "Which editor do you use?"})
    world.questions["acorn"] = [other]
    world.ai_error = LLMLimitError(None)
    add(client, "acorn")
    work()
    assert statuses(client) == ["needs_you"]
    assert "free limit" in view(client)["items"][0]["warning"]


def test_closed_and_changed_forms_dont_stop_the_others(client, world):
    add(client, "acorn", "birch", "cedar")
    work()
    answer(client, "60 days")
    del world.questions["acorn"]
    world.questions["birch"] = [NOTICE, WHY]
    review(client)
    work(prepare.open_next)
    assert statuses(client) == ["failed", "waiting", "open"]
    assert view(client)["items"][0]["reason"] == "This job isn't open anymore."
    work()
    # The earlier answer was saved, so only the new question is asked.
    assert statuses(client)[1] == "needs_you"
    [question] = view(client)["questions"]
    assert question["question"]["label"] == WHY.label

    world.questions["acorn"] = [NOTICE]
    client.put("/api/batch/again")
    work()
    assert statuses(client)[0] == "ready"


def test_unexpected_errors_are_recorded(client, world, monkeypatch):
    def fail(*args):
        raise KeyError("secret detail")

    monkeypatch.setattr(greenhouse, "read_form", fail)
    add(client, "acorn")
    work()
    [item] = view(client)["items"]
    assert (item["status"], item["reason"]) == (
        "failed",
        "Something went wrong. Try again.",
    )


def test_pause_skip_and_remove(client, world):
    add(client, "acorn", "birch", "cedar")
    work()
    answer(client, "60 days")
    change(client, "acorn", "skip")
    review(client)
    work(prepare.open_next)
    assert statuses(client) == ["skipped", "open", "ready"]
    review(client, False)
    world.close("birch", "not_submitted")
    work(prepare.open_next)
    assert statuses(client) == ["skipped", "not_submitted", "ready"]
    change(client, "acorn", "unskip")
    client.delete("/api/batch/cedar/1")
    assert statuses(client) == ["ready", "not_submitted"]
    client.delete("/api/batch")
    assert view(client)["items"] == []
    assert change(client, "acorn", "skip").status_code == 422


def test_open_now_works_with_missing_answers(client, world):
    add(client, "acorn")
    assert change(client, "acorn", "open").status_code == 422
    work()
    change(client, "acorn", "open")
    work(prepare.open_next)
    assert statuses(client) == ["open"]


def test_waits_for_a_form_opened_on_the_apply_page(client, world):
    add(client, "acorn")
    work()
    answer(client, "60 days")
    body = {"company": "birch", "job_id": "1", "answers": {}}
    client.post("/api/applications/fill", json=body)
    review(client)
    work(prepare.open_next)
    assert statuses(client) == ["ready"]
    world.close("birch", "not_submitted")
    work(prepare.open_next)
    assert statuses(client) == ["open"]


def test_continues_after_a_restart_without_opening_windows(client, world, monkeypatch):
    add(client, "acorn", "birch")
    work()
    answer(client, "60 days")
    with change_batch() as batch:
        batch.reviewing = True
        batch.items[0].stage = "preparing"
        batch.items[1].stage = "opening"
    monkeypatch.setattr(prepare, "threading", MagicMock())
    prepare.start_workers()
    work()
    work(prepare.open_next)
    assert statuses(client) == ["ready", "ready"]
    assert world.tasks == []


def test_uses_a_changed_profile(client, world):
    add(client, "acorn")
    work()
    assert view(client)["outdated"] is False
    profile = client.get("/api/profile").json()
    profile["details"]["notice_period_days"] = 30
    client.put("/api/profile", json=profile)
    assert view(client)["outdated"] is True
    client.put("/api/batch/again")
    work()
    assert statuses(client) == ["ready"]
    assert view(client)["outdated"] is False


def test_adding_jobs(client, world):
    add(client, "acorn", "birch")
    work()
    assert client.get("/api/jobs").json()["batched"] == ["acorn/1", "birch/1"]
    applications.add_open(
        Application(
            company="acorn",
            job_id="1",
            company_name="Acorn",
            title="Engineer",
            location="",
            url="",
            status="applied",
            date=datetime.now(UTC),
        )
    )
    # Finished jobs make room.
    add(client, "cedar")
    names = [item["job"]["company"] for item in view(client)["items"]]
    assert names == ["birch", "cedar"]
    assert add(client, "nowhere").status_code == 422
