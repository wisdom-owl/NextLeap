"""Read and fill application forms on Greenhouse. Only this module knows Greenhouse."""

import html
import json
import re
from typing import Literal
from urllib.parse import SplitResult, parse_qs, urlsplit

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import FilePayload, Locator, Page, Request, Response

from backend.apply import controls
from backend.apply.controls import NotFilledError
from backend.apply.forms import (
    ApplyError,
    Form,
    Job,
    Kind,
    Posting,
    Question,
    TemporaryError,
    closed_job,
    plain_lines,
    plain_text,
    unreadable_form,
)
from backend.apply.web import get
from backend.profile.words import plain_words

FORM_URL = "https://job-boards.greenhouse.io/embed/job_app"
# Redirects to the form of the right company when only the job number is known.
_FIND_URL = "https://boards.greenhouse.io/embed/job_app"
_API_URL = "https://boards-api.greenhouse.io/v1/boards"
_HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io"}
_FORM_DATA = "window.__remixContext = "
_MONTHS = """January February March April May June July August September October
November December""".split()  # noqa: SIM905

# Long lists are searched by typing, because only their start is loaded.
_TYPE_ABOVE = 20
# "India +91"
_DIAL_CODE = re.compile(r"\s*\+[\d\s-]+$")
# React, which runs the form, marks the parts of the page it has taken over.
_HAS_SCRIPTS = """() => Object.keys(document.querySelector("#application-form"))
    .some((key) => key.startsWith("__react"))"""
# The page can't upload before it has fetched where to.
_CAN_UPLOAD = """() => performance.getEntries()
    .some(({ name }) => name.includes("presigned_fields"))"""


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
            "NextLeap doesn't know this kind of link. It can use job links from "
            "greenhouse.io, jobs.lever.co and jobs.ashbyhq.com, and links from a "
            "company's site when they contain gh_jid=."
        )
    target = get(_FIND_URL, token=number).headers.get("location", "")
    company = parse_qs(urlsplit(target).query).get("for")
    if not company:
        raise closed_job()
    return company[0], number


def form_url(company: str, job_id: str) -> str:
    return str(httpx.URL(FORM_URL, params={"for": company, "token": job_id}))


def job_url(company: str, job_id: str) -> str:
    return f"https://job-boards.greenhouse.io/{company}/jobs/{job_id}"


def read_form(company: str, job_id: str) -> Form:
    """Return the job and every question its application form asks."""
    response = get(FORM_URL, **{"for": company, "token": job_id})
    if response.status_code != 200:
        raise closed_job()
    try:
        return parse_form(company, job_id, response.text)
    except (KeyError, ValueError, StopIteration, TypeError) as exc:
        raise unreadable_form() from exc


def list_jobs(company: str) -> list[Posting]:
    """Return every open job of a company."""
    response = get(f"{_API_URL}/{company}/jobs")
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


def read_company_name(company: str) -> str:
    response = get(f"{_API_URL}/{company}")
    return _company_name(response.json()["name"]) if response.is_success else company


def read_description(company: str, job_id: str) -> str:
    """Return a job's description as plain text, one line per paragraph."""
    response = get(f"{_API_URL}/{company}/jobs/{job_id}")
    if response.status_code != 200:
        raise closed_job()
    return plain_lines(html.unescape(response.json().get("content") or ""))


def find_school(company: str, name: str) -> str | None:
    """Return a school as the company's list spells it, or None if it isn't there."""
    # Some lists number their entries, such as "0 - Other".
    wanted = re.compile(rf"(\d+ - )?{re.escape(name)}", re.IGNORECASE)
    found = _education(company, "schools", term=name)
    return next((school for school in found if wanted.fullmatch(school)), None)


def wait_until_ready(page: Page) -> None:
    page.locator("#application-form").wait_for(timeout=20_000)
    page.wait_for_function(_HAS_SCRIPTS, timeout=20_000)


def fill_question(page: Page, question: Question, values: list[str]) -> None:
    if question.id == "race" and not _open_race(page, values[0]):
        return
    boxes = page.locator(f'input[type="checkbox"][id^="{question.id}_"]')
    field = page.locator(f'[id="{question.id}"]')
    # Lists of checkboxes come in a group that has the question's id.
    field.or_(boxes).first.wait_for(state="attached", timeout=controls.WAIT_MS)
    if boxes.count():
        for value in values:
            controls.tick(page, boxes, value)
    elif field.get_attribute("role") == "combobox":
        for value in values:
            _choose(page, question, field, value)
    else:
        _type(question, field, values[0])


def _open_race(page: Page, race: str) -> bool:
    """Answer the question that comes before Race. Returns whether Race is asked."""
    # The page shows Race only to those who first say they aren't Hispanic.
    before = page.locator('[id="hispanic_ethnicity"]')
    if not before.count():
        return True
    if plain_words(race) == plain_words("Hispanic or Latino"):
        answer = "Yes"
    elif race.lower().startswith("decline"):
        answer = race
    else:
        answer = "No"
    question = Question(
        id="hispanic_ethnicity", label="Hispanic/Latino", required=True, kind="choice"
    )
    _choose(page, question, before, answer)
    return answer == "No"


def _type(question: Question, field: Locator, value: str) -> None:
    if question.id == "phone":
        # The country next to it already gives the code.
        value = re.sub(r"^\+91[\s-]*", "", value)
    field.fill(value, timeout=controls.WAIT_MS)
    shown = field.input_value()
    if question.id == "phone":
        shown, value = (re.sub(r"\D", "", text) for text in (shown, value))
        accepted = shown.endswith(value)
    else:
        accepted = shown.split() == value.split()
    if not accepted:
        raise NotFilledError(f"The form changed it to: {shown or 'nothing'}")


def _choose(page: Page, question: Question, field: Locator, value: str) -> None:
    is_place = question.id == "candidate-location"
    options = page.locator(".select__option")
    try:
        if question.kind == "search" or len(question.options) > _TYPE_ABOVE:
            controls.choose_typed(field, options, value, is_place, strip=_DIAL_CODE)
        else:
            field.click(timeout=controls.WAIT_MS)
            controls.pick(options, value, controls.is_same)
    except NotFilledError:
        field.press("Escape")
        raise
    control = page.locator(".select__control").filter(has=field)
    if not control.locator(".select__single-value, .select__multi-value").count():
        raise NotFilledError(f"The form didn't accept: {value}")


def attach(page: Page, question: Question, file: FilePayload) -> None:
    try:
        page.wait_for_function(_CAN_UPLOAD, timeout=20_000)
        # A moment for the page to take it in.
        page.wait_for_timeout(300)
    except PlaywrightError as exc:
        raise NotFilledError("Attach your resume yourself.") from exc
    field = page.locator(f'input[type="file"][id="{question.id}"]')
    field.set_input_files(file, timeout=controls.WAIT_MS)
    # The form shows the file's name once it has the file.
    group = page.locator(f'[aria-labelledby="upload-label-{question.id}"]')
    try:
        group.get_by_text(file["name"]).first.wait_for(timeout=20_000)
    except PlaywrightError as exc:
        raise NotFilledError("Attach your resume yourself.") from exc


def is_submission(request: Request, job_id: str) -> bool:
    path = urlsplit(request.url).path
    return request.method == "POST" and path.endswith(f"/jobs/{job_id}")


def outcome(response: Response) -> Literal["refused", "unknown"]:
    # Refused, for example because of the CAPTCHA, so nothing was submitted.
    return "refused" if response.status >= 400 else "unknown"


def is_confirmation(address: SplitResult, job_id: str) -> bool:
    is_this_job = f"token={job_id}" in address.query.split("&") or (
        f"/jobs/{job_id}/" in address.path
    )
    return address.path.endswith("/confirmation") and is_this_job


def parse_form(company: str, job_id: str, page: str) -> Form:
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
        label=plain_text(item["label"]),
        description=plain_text(item.get("description") or ""),
        required=bool(item["required"]),
        kind={
            "input_text": "text",
            "textarea": "long_text",
            "input_file": "file",
            "multi_value_single_select": "choice",
            "multi_value_multi_select": "choices",
        }[field["type"]],
        options=[plain_text(value["label"]) for value in field.get("values") or []],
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
        label=plain_text(item["name"]),
        required=bool(item["required"]),
        kind=kinds.get(item["answer_type"]["key"], "text"),
        options=[plain_text(option["name"]) for option in item["answer_options"]],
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
    response = get(f"{_API_URL}/{company}/education/{kind}", **query)
    if response.status_code != 200:
        raise TemporaryError("Greenhouse didn't send its education lists. Try again.")
    return [item["text"].strip() for item in response.json()["items"]]


def _company_name(text: str) -> str:
    return re.sub(r"\s+(job board|careers|jobs)$", "", text.strip(), flags=re.I)
