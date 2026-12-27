import imaplib
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import app as api
from backend.applications import store as applications
from backend.applications.store import Application, add_application, close_window
from backend.apply import greenhouse, session, web
from backend.apply.filler import Result
from backend.apply.forms import ApplyError, Form, Job, Question
from backend.jobs import search
from backend.jobs.search import FoundJob
from backend.profile import build
from backend.profile.schema import Resume


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Stop any test from reaching a real job site or the inbox for alerts."""

    def refuse(*args, **kwargs):
        raise httpx.ConnectError("Tests are offline.")

    monkeypatch.setattr(web._client, "request", refuse)
    monkeypatch.setattr(web, "_RETRY_SECONDS", 0)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", refuse)
    # Set, so that the ones in backend/.env aren't used.
    monkeypatch.setenv("ALERTS_EMAIL", "")
    monkeypatch.setenv("ALERTS_APP_PASSWORD", "")


@pytest.fixture
def markdown():
    """A made-up resume, in the form extract_pdf() returns it."""
    return """\
Pune, India | +91 98765 43210 | [asha@example.com](mailto:asha@example.com) \
| [LinkedIn](https://www.linkedin.com/in/asha-rao/)

# **Asha Rao**

## **Experience**

**Acme** | **Engineer** Pune, India | Jul 2021 – Present

### **Billing Platform**

- Cut invoice errors by **40%** , saving the team’s time.

## **Projects**

**Trail Finder**

- | [GitHub](https://github.com/asha/trails)

- Built a hiking map with JavaScript for **2,000 users**.

## **Skills**

**Languages** Python, JavaScript, C++
"""


@pytest.fixture
def parsed():
    """What a correct AI answer for the made-up resume looks like."""
    return Resume.model_validate(
        {
            "summary": None,
            "location": "Pune, India",
            "experience": [
                {
                    "company": "Acme",
                    "title": "Engineer",
                    "location": "Pune, India",
                    "start": "Jul 2021",
                    "end": "Present",
                    "projects": [
                        {
                            "name": "Billing Platform",
                            "highlights": [
                                "Cut invoice errors by 40%, saving the team's time."
                            ],
                        }
                    ],
                    "highlights": [],
                }
            ],
            "projects": [
                {
                    "name": "Trail Finder",
                    "context": None,
                    "date": None,
                    "link": "LINK_2",
                    "highlights": [
                        "Built a hiking map with JavaScript for 2,000 users."
                    ],
                }
            ],
            "skills": [{"group": "Languages", "items": ["Python", "C++"]}],
            "achievements": [],
            "education": [],
        }
    )


@pytest.fixture
def sent(monkeypatch, tmp_path, markdown, parsed):
    """Run in an empty folder with a fake AI, and record the text it is sent."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(build, "extract_pdf", lambda path: markdown)
    texts = []

    def fake_parse(text):
        texts.append(text)
        return parsed

    monkeypatch.setattr(build, "parse_resume", fake_parse)
    return texts


class World:
    """The practice forms by company, and what NextLeap did with them."""

    def __init__(self):
        notice = Question(
            id="question_1",
            label="Notice period?",
            required=True,
            kind="text",
            field="1",
        )
        self.questions = {name: [notice] for name in ("acorn", "birch", "cedar")}
        # Set to the error that reading a company's form ends with.
        self.form_errors = {}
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
        if company in world.form_errors:
            raise world.form_errors[company]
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
        add_application(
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
