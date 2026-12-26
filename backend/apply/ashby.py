"""Read and fill job application forms on Ashby. Only this module knows Ashby.

Ashby's page sends every answer to Ashby as soon as it is entered, not on Submit.
"""

import json
import re
from datetime import date
from typing import Literal
from urllib.parse import SplitResult, quote, unquote, urlsplit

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
    closed_job,
    plain_lines,
    plain_text,
    unreadable_form,
)
from backend.apply.web import ask, get

HOST = "jobs.ashbyhq.com"
PAGES_URL = f"https://{HOST}"
TEXTING_NOTE = "Choose on the form whether the company may send you text messages."
_LIST_URL = "https://api.ashbyhq.com/posting-api/job-board"
_PAGE_DATA = "window.__appData = "

# What the form page itself asks for. It isn't documented, so it may change.
_FORM_URL = f"{PAGES_URL}/api/non-user-graphql?op=ApiJobPosting"
_FORM_QUERY = """
query ApiJobPosting($company: String!, $job: String!) {
  jobPosting(organizationHostedJobsPageName: $company, jobPostingId: $job) {
    title locationName locationAddress secondaryLocationNames descriptionHtml
    applicationForm {
      sections { isHidden fieldEntries { field isRequired descriptionHtml isHidden } }
    }
  }
}"""

_KNOWN = {
    "_systemfield_name": "full_name",
    "_systemfield_email": "email",
    "_systemfield_resume": "resume",
    "_systemfield_location": "candidate-location",
}
_KINDS: dict[str, Kind] = {
    "String": "text",
    "Email": "text",
    "Phone": "text",
    "LongText": "long_text",
    "Number": "number",
    "Date": "date",
    "Boolean": "choice",
    "ValueSelect": "choice",
    "MultiValueSelect": "choices",
    "Location": "search",
    "File": "file",
}


def find_job(link: str) -> tuple[str, str]:
    match = re.match(r"/([^/]+)/([0-9a-f-]{36})(/|$)", urlsplit(link.strip()).path)
    if not match:
        raise closed_job()
    return unquote(match[1]), match[2]


def job_url(company: str, job_id: str) -> str:
    return f"{PAGES_URL}/{quote(company)}/{job_id}"


def form_url(company: str, job_id: str) -> str:
    return f"{job_url(company, job_id)}/application"


def list_jobs(company: str) -> list[Posting]:
    response = get(f"{_LIST_URL}/{quote(company)}")
    if response.status_code != 200:
        raise ApplyError(f"Ashby has no job list for {company}.")
    return [
        Posting(
            site="ashby",
            company=company,
            id=job["id"],
            company_name="",
            title=" ".join(job["title"].split()),
            location=_location(
                [job["location"], *(x["location"] for x in job["secondaryLocations"])],
                ((job.get("address") or {}).get("postalAddress") or {}).get(
                    "addressCountry"
                ),
            ),
            posted=job["publishedAt"],
            description=job.get("descriptionPlain") or "",
        )
        for job in response.json()["jobs"]
        if job.get("isListed", True)
    ]


def read_company_name(company: str) -> str:
    page = get(f"{PAGES_URL}/{quote(company)}").text
    try:
        start = page.index(_PAGE_DATA) + len(_PAGE_DATA)
        data, _ = json.JSONDecoder().raw_decode(page, start)
        return data["organization"]["name"]
    except (KeyError, ValueError, TypeError):
        return company


def read_description(company: str, job_id: str) -> str:
    return plain_lines(_read_job(company, job_id)["descriptionHtml"] or "")


def read_form(company: str, job_id: str) -> Form:
    job = _read_job(company, job_id)
    try:
        return parse_form(company, job_id, read_company_name(company), job)
    except (KeyError, ValueError, TypeError) as exc:
        raise unreadable_form() from exc


def parse_form(company: str, job_id: str, company_name: str, job: dict) -> Form:
    questions: list[Question] = []
    for section in job["applicationForm"]["sections"]:
        for entry in [] if section["isHidden"] else section["fieldEntries"]:
            question = _question(entry)
            if question.id == "phone" and any(q.id == "phone" for q in questions):
                question.id = f"question_{question.field}"
            # An unknown control the user may skip is left for them to see.
            is_known = question.kind != "other" or question.required
            if is_known and not entry["isHidden"]:
                questions.append(question)
    return Form(
        job=Job(
            site="ashby",
            company=company,
            id=job_id,
            company_name=company_name,
            title=job["title"].strip(),
            location=_location(
                [job["locationName"] or "", *(job["secondaryLocationNames"] or [])],
                None,
            ),
        ),
        questions=questions,
    )


def wait_until_ready(page: Page) -> None:
    page.locator("[data-field-path]").first.wait_for(timeout=20_000)


def fill_question(page: Page, question: Question, values: list[str]) -> None:
    entry = page.locator(f'[data-field-path="{question.field}"]')
    entry.wait_for(timeout=controls.WAIT_MS)
    buttons = entry.locator("button[data-option]")
    boxes = entry.locator('input[type="radio"], input[type="checkbox"]')
    field = entry.locator("input, textarea").first
    if buttons.count():
        button = buttons.and_(page.locator(f'[data-option="{values[0].lower()}"]'))
        button.click(timeout=controls.WAIT_MS)
        if button.get_attribute("aria-pressed") != "true":
            raise NotFilledError(f"The form didn't accept: {values[0]}")
    elif field.get_attribute("role") == "combobox":
        for value in values:
            options = page.get_by_role("option")
            controls.choose_typed(field, options, value, question.kind == "search")
    elif question.options:
        for value in values:
            controls.tick(page, boxes, value)
    elif question.kind == "date":
        _enter_date(field, values[0])
    else:
        controls.type_text(field, values[0])
        # Some phone fields come with a question that isn't in the form's data.
        if boxes.count():
            raise NotFilledError(TEXTING_NOTE)


def attach(page: Page, question: Question, file: FilePayload) -> None:
    entry = page.locator(f'[data-field-path="{question.field}"]')
    field = entry.locator('input[type="file"]')
    field.set_input_files(file, timeout=controls.WAIT_MS)
    try:
        # The page shows the file's name once Ashby has the file.
        entry.get_by_text(file["name"]).first.wait_for(timeout=20_000)
    except PlaywrightError as exc:
        raise NotFilledError("Attach your resume yourself.") from exc


def is_submission(request: Request, job_id: str) -> bool:
    is_sending = re.search(r"\bop=ApiSubmit\w*(Application|Multiple)", request.url)
    return bool(is_sending) and job_id in (request.post_data or "")


def outcome(response: Response) -> Literal["applied", "refused", "unknown"]:
    if response.status >= 400:
        return "refused"
    try:
        reply = next(iter(response.json()["data"].values()))
        blocked = (reply.get("messages") or {}).get("blockMessageForCandidateHtml")
        accepted = reply["applicationFormResult"]["__typename"] == "FormSubmitSuccess"
    except (PlaywrightError, AttributeError, KeyError, StopIteration, TypeError):
        return "unknown"
    # Otherwise the form comes back with what to correct.
    return "applied" if accepted and not blocked else "refused"


def is_confirmation(address: SplitResult, job_id: str) -> bool:
    # Ashby confirms on the same page, which outcome() reads from its reply.
    return False


def _read_job(company: str, job_id: str) -> dict:
    query = {
        "operationName": "ApiJobPosting",
        "variables": {"company": company, "job": job_id},
        "query": _FORM_QUERY,
    }
    response = ask(_FORM_URL, query)
    try:
        job = response.json()["data"]["jobPosting"]
    except (KeyError, ValueError, TypeError) as exc:
        raise unreadable_form() from exc
    if not job:
        raise closed_job()
    return job


def _location(places: list[str], country: str | None) -> str:
    text = "; ".join(place for place in places if place)
    if country and country.lower() not in text.lower():
        text = f"{text}, {country}".removeprefix(", ")
    return text


def _question(entry: dict) -> Question:
    field = entry["field"]
    path, kind = field["path"], field["type"]
    options = [option["label"] for option in field.get("selectableValues") or []]
    return Question(
        id=_KNOWN.get(path) or ("phone" if kind == "Phone" else f"question_{path}"),
        label=plain_text(field["title"]),
        description=plain_text(entry.get("descriptionHtml") or ""),
        required=bool(entry["isRequired"]),
        kind=_KINDS.get(kind, "other"),
        options=["Yes", "No"] if kind == "Boolean" else options,
        field=path,
    )


def _enter_date(field: Locator, value: str) -> None:
    try:
        typed = date.fromisoformat(value).strftime("%m/%d/%Y")
    except ValueError as exc:
        raise NotFilledError(f"This isn't a date: {value}") from exc
    field.click(timeout=controls.WAIT_MS)
    field.press_sequentially(typed)
    field.press("Enter")
    field.press("Escape")
    if field.input_value() != typed:
        raise NotFilledError(f"The form changed it to: {field.input_value()}")
