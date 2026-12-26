from pathlib import Path

import httpx
import pytest

from backend.apply import greenhouse
from backend.apply import web as web_module
from backend.apply.forms import ApplyError
from backend.apply.greenhouse import (
    find_job,
    find_school,
    list_jobs,
    read_description,
    read_form,
)

PRACTICE = Path(__file__).with_name("practice_form.html").read_text(encoding="utf-8")


@pytest.fixture
def web(monkeypatch):
    """Fake responses by address, so no test reaches the internet."""
    replies = {}

    def request(method, url, params):
        reply = replies[url]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(web_module._client, "request", request)
    return replies


@pytest.mark.parametrize(
    "link",
    [
        "https://job-boards.greenhouse.io/acme/jobs/42",
        " https://boards.greenhouse.io/acme/jobs/42?gh_src=abc ",
        "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=42",
    ],
)
def test_finds_job_in_greenhouse_links(web, link):
    assert find_job(link) == ("acme", "42")


def test_finds_company_behind_a_link_on_its_own_site(web):
    target = "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=42"
    web[greenhouse._FIND_URL] = httpx.Response(301, headers={"location": target})
    assert find_job("https://acme.example/careers/?gh_jid=42") == ("acme", "42")


@pytest.mark.parametrize("link", ["", "hello", "https://jobs.example/1", "x?gh_jid=a"])
def test_rejects_other_links(web, link):
    with pytest.raises(ApplyError, match="doesn't know this kind of link"):
        find_job(link)


def test_explains_closed_jobs(web):
    web[greenhouse._FIND_URL] = httpx.Response(404)
    web[greenhouse.FORM_URL] = httpx.Response(302)
    with pytest.raises(ApplyError, match="isn't open"):
        find_job("https://acme.example/?gh_jid=42")
    with pytest.raises(ApplyError, match="isn't open"):
        read_form("acme", "42")


def test_explains_no_connection_and_unknown_pages(web):
    web[greenhouse.FORM_URL] = httpx.ConnectError("no")
    with pytest.raises(ApplyError, match="Could not reach job-boards.greenhouse.io"):
        read_form("acme", "42")
    web[greenhouse.FORM_URL] = httpx.Response(200, text="<html>New design</html>")
    with pytest.raises(ApplyError, match="can't read this form"):
        read_form("acme", "42")


def test_reads_questions(web):
    web[greenhouse.FORM_URL] = httpx.Response(200, text=PRACTICE)
    form = read_form("practice", "1")
    questions = {question.id: question for question in form.questions}
    assert form.job.company_name == "Practice Co"
    # The page asks for these, though the job's own list doesn't mention them so.
    assert list(questions)[3:6] == ["country", "phone", "candidate-location"]
    assert questions["question_2"].options == ["30 days", "60 days"]
    assert questions["question_3"].description == "Per year, in lakhs"
    assert not questions["question_1"].required


def test_lists_jobs_and_reads_a_description(web):
    url = f"{greenhouse._API_URL}/acme/jobs"
    job = {
        "id": 42,
        "title": " Data  Engineer ",
        "company_name": "Acme Job Board",
        "location": {"name": "Pune"},
        "first_published": "2026-03-01T10:00:00-05:00",
        "updated_at": "2026-04-01T10:00:00-05:00",
    }
    web[url] = httpx.Response(200, json={"jobs": [job]})
    [posting] = list_jobs("acme")
    assert (posting.id, posting.title) == ("42", "Data Engineer")
    assert (posting.company_name, posting.posted.month) == ("Acme", 3)

    content = "&lt;p&gt;Hi &amp;amp; welcome&lt;/p&gt;&lt;li&gt;2+ years&lt;/li&gt;"
    web[f"{url}/42"] = httpx.Response(200, json={"content": content})
    assert read_description("acme", "42") == "Hi & welcome\n2+ years"
    web[url] = httpx.Response(404)
    with pytest.raises(ApplyError, match="no job list for acme"):
        list_jobs("acme")


def test_finds_school_as_the_company_lists_it(web):
    url = f"{greenhouse._API_URL}/acme/education/schools"
    names = [{"text": "Christian Brothers University"}, {"text": "0 - Other"}]
    web[url] = httpx.Response(200, json={"items": names})
    assert find_school("acme", "Other") == "0 - Other"
    assert find_school("acme", "Brothers") is None
