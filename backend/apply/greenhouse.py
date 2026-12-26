"""Read job application forms. The only module that knows how Greenhouse works."""

import html
import json
import re
from datetime import datetime
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import httpx
from pydantic import BaseModel

FORM_URL = "https://job-boards.greenhouse.io/embed/job_app"
# Redirects to the form of the right company when only the job number is known.
_FIND_URL = "https://boards.greenhouse.io/embed/job_app"
_API_URL = "https://boards-api.greenhouse.io/v1/boards"
_HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io"}
_FORM_DATA = "window.__remixContext = "
_MONTHS = """January February March April May June July August September October
November December""".split()  # noqa: SIM905

Kind = Literal["text", "long_text", "choice", "choices", "search", "file", "consent"]


class ApplyError(Exception):
    """An application form could not be used. The message is safe to show."""


class Job(BaseModel):
    company: str
    id: str
    company_name: str
    title: str
    location: str


class Posting(BaseModel):
    """An open job in a company's list."""

    company: str
    id: str
    company_name: str
    title: str
    location: str
    posted: datetime


class Question(BaseModel):
    # The id of the control on the page. Its options add their own ending.
    id: str
    label: str
    description: str = ""
    required: bool
    kind: Kind
    options: list[str] = []


class Form(BaseModel):
    job: Job
    questions: list[Question]


def find_job(link: str) -> tuple[str, str]:
    """Return the company and job number behind a job link."""
    parts = urlsplit(link.strip())
    query = {key: values[0] for key, values in parse_qs(parts.query).items()}
    if parts.hostname in _HOSTS:
        if match := re.fullmatch(r"/([\w-]+)/jobs/(\d+)/?", parts.path):
            return match[1], match[2]
        if query.get("for") and query.get("token", "").isdigit():
            return query["for"], query["token"]
    number = query.get("gh_jid") or query.get("token", "")
    if not number.isdigit():
        raise ApplyError(
            "This isn't a Greenhouse job link. NextLeap can fill links from "
            "greenhouse.io, or from a company's site when they contain gh_jid=."
        )
    target = _get(_FIND_URL, token=number).headers.get("location", "")
    company = parse_qs(urlsplit(target).query).get("for")
    if not company:
        raise _closed()
    return company[0], number


def form_url(company: str, job_id: str) -> str:
    return str(httpx.URL(FORM_URL, params={"for": company, "token": job_id}))


def read_form(company: str, job_id: str) -> Form:
    """Return the job and every question its application form asks."""
    response = _get(FORM_URL, **{"for": company, "token": job_id})
    if response.status_code != 200:
        raise _closed()
    try:
        return _parse_form(company, job_id, response.text)
    except (KeyError, ValueError, StopIteration, TypeError) as exc:
        raise ApplyError(
            "NextLeap can't read this form. Apply on the company's site instead."
        ) from exc


def list_jobs(company: str) -> list[Posting]:
    """Return every open job of a company."""
    response = _get(f"{_API_URL}/{company}/jobs")
    if response.status_code != 200:
        raise ApplyError(f"Greenhouse has no job list for {company}.")
    return [
        Posting(
            company=company,
            id=str(job["id"]),
            company_name=_company_name(job.get("company_name") or company),
            title=" ".join(job["title"].split()),
            location=(job.get("location") or {}).get("name") or "",
            posted=job.get("first_published") or job["updated_at"],
        )
        for job in response.json()["jobs"]
    ]


def read_description(company: str, job_id: str) -> str:
    """Return a job's description as plain text, one line per paragraph."""
    response = _get(f"{_API_URL}/{company}/jobs/{job_id}")
    if response.status_code != 200:
        raise _closed()
    content = html.unescape(response.json().get("content") or "")
    lines = re.split(r"</(?:p|li|h\d|div)>|<br\s*/?>", content)
    return "\n".join(line for part in lines if (line := _plain(part)))


def find_school(company: str, name: str) -> str | None:
    """Return a school as the company's list spells it, or None if it isn't there."""
    # Some lists number their entries, such as "0 - Other".
    wanted = re.compile(rf"(\d+ - )?{re.escape(name)}", re.IGNORECASE)
    found = _education(company, "schools", term=name)
    return next((school for school in found if wanted.fullmatch(school)), None)


def _parse_form(company: str, job_id: str, page: str) -> Form:
    start = page.index(_FORM_DATA) + len(_FORM_DATA)
    data, _ = json.JSONDecoder().raw_decode(page, start)
    routes = data["state"]["loaderData"].values()
    post = next(r["jobPost"] for r in routes if r and "jobPost" in r)

    questions = [q for item in post["questions"] for q in _questions(item)]
    questions += _employment(post["employment"])
    questions += _schooling(company, post["education_config"])
    for section in post.get("eeoc_sections") or []:
        # The others are voluntary and left for the user to see on the form.
        questions += [
            question
            for item in section["questions"]
            for question in _questions(item)
            if question.required or question.id == "gender"
        ]
    demographic = post.get("demographic_questions") or {}
    questions += [_demographic(item) for item in demographic.get("questions", [])]
    questions += _data_consents(post.get("data_compliance") or {})
    return Form(
        job=Job(
            company=company,
            id=job_id,
            company_name=_company_name(post["company_name"]),
            title=post["title"].strip(),
            location=post["job_post_location"] or "",
        ),
        questions=questions,
    )


def _questions(item: dict) -> list[Question]:
    field = item["fields"][0]
    question = Question(
        id=field["name"],
        label=_plain(item["label"]),
        description=_plain(item.get("description") or ""),
        required=bool(item["required"]),
        kind={
            "input_text": "text",
            "textarea": "long_text",
            "input_file": "file",
            "multi_value_single_select": "choice",
            "multi_value_multi_select": "choices",
        }[field["type"]],
        options=[_plain(value["label"]) for value in field.get("values") or []],
    )
    if question.id == "candidate_location":
        question.id = "candidate-location"
        question.kind = "search"
    if question.id == "phone":
        # The page adds this itself, to know the number's country code.
        country = Question(
            id="country",
            label="Country (for your phone number)",
            required=question.required,
            kind="search",
        )
        return [country, question]
    return [question]


def _demographic(item: dict) -> Question:
    kinds: dict[str, Kind] = {"SINGLE_SELECT": "choice", "MULTI_SELECT": "choices"}
    return Question(
        id=str(item["id"]),
        label=_plain(item["name"]),
        required=bool(item["required"]),
        kind=kinds.get(item["answer_type"]["key"], "text"),
        options=[_plain(option["name"]) for option in item["answer_options"]],
    )


def _data_consents(rules: dict) -> list[Question]:
    labels = {
        "requires_processing_consent": "Consent to processing your data",
        "requires_retention_consent": "Consent to keeping your data",
        "demographic_data_consent_applies": "Consent to using your personal answers",
    }
    return [
        Question(id=key, label=label, required=True, kind="consent")
        for key, label in labels.items()
        if rules.get(key)
    ]


def _employment(setting: str) -> list[Question]:
    if setting == "hidden":
        return []
    fields: list[tuple[str, str, Kind, list[str]]] = [
        ("company-name-0", "Latest job: company", "text", []),
        ("title-0", "Latest job: title", "text", []),
        ("current-role-0", "Latest job: current role", "choices", ["Current role"]),
        ("start-date-month-0", "Latest job: start month", "choice", _MONTHS),
        ("start-date-year-0", "Latest job: start year", "text", []),
        ("end-date-month-0", "Latest job: end month", "choice", _MONTHS),
        ("end-date-year-0", "Latest job: end year", "text", []),
    ]
    return [
        Question(
            id=id,
            label=label,
            kind=kind,
            options=options,
            required=setting == "required" and id != "current-role-0",
        )
        for id, label, kind, options in fields
    ]


def _schooling(company: str, settings: dict) -> list[Question]:
    fields: list[tuple[str, str, str, Kind]] = [
        ("school_name", "school--0", "School", "search"),
        ("degree", "degree--0", "Degree", "choice"),
        ("discipline", "discipline--0", "Discipline", "choice"),
        ("start_month", "start-month--0", "Education start month", "choice"),
        ("start_year", "start-year--0", "Education start year", "text"),
        ("end_month", "end-month--0", "Education end month", "choice"),
        ("end_year", "end-year--0", "Education end year", "text"),
    ]
    questions = []
    for key, id, label, kind in fields:
        setting = settings.get(key) or "hidden"
        if setting == "hidden":
            continue
        options = _MONTHS if key.endswith("month") else []
        if key in ("degree", "discipline"):
            options = _education(company, f"{key}s")
        questions.append(
            Question(
                id=id,
                label=label,
                kind=kind,
                options=options,
                required=setting == "required",
            )
        )
    return questions


def _education(company: str, kind: str, **query: str) -> list[str]:
    """Return a company's list of schools, degrees or disciplines."""
    response = _get(f"{_API_URL}/{company}/education/{kind}", **query)
    if response.status_code != 200:
        raise ApplyError("Greenhouse didn't send its education lists. Try again.")
    return [item["text"].strip() for item in response.json()["items"]]


def _get(url: str, **query: str) -> httpx.Response:
    try:
        return httpx.get(url, params=query, timeout=20)
    except httpx.HTTPError as exc:
        raise ApplyError(
            "Could not reach Greenhouse. Check your internet connection and try again."
        ) from exc


def _company_name(text: str) -> str:
    return re.sub(r"\s+(job board|careers|jobs)$", "", text.strip(), flags=re.I)


def _closed() -> ApplyError:
    return ApplyError("This job isn't open anymore, or the link is incomplete.")


def _plain(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text))
    return " ".join(html.unescape(text).split())
