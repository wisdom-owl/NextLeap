"""Read and fill job application forms on Lever. Only this module knows Lever."""

import html
import json
import re
from typing import Literal
from urllib.parse import SplitResult, urlsplit

from playwright.sync_api import FilePayload, Page, Request, Response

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
from backend.apply.web import get

HOST = "jobs.lever.co"
PAGES_URL = f"https://{HOST}"
_API_URL = "https://api.lever.co/v0/postings"

_CONTROL = re.compile(r"<(input|select|textarea)\b([^>]*)>")
_KNOWN = {
    "name": ("full_name", "text"),
    "email": ("email", "text"),
    "phone": ("phone", "text"),
    "location": ("candidate-location", "search"),
    "org": ("question_org", "text"),
    "resume": ("resume", "file"),
}
_CARD_KINDS: dict[str, Kind] = {
    "text": "text",
    "textarea": "long_text",
    "multiple-choice": "choice",
    "dropdown": "choice",
    "multiple-select": "choices",
    "file-upload": "file",
}


def find_job(link: str) -> tuple[str, str]:
    match = re.match(r"/([\w.-]+)/([0-9a-f-]{36})(/|$)", urlsplit(link.strip()).path)
    if not match:
        raise closed_job()
    return match[1], match[2]


def job_url(company: str, job_id: str) -> str:
    return f"{PAGES_URL}/{company}/{job_id}"


def form_url(company: str, job_id: str) -> str:
    return f"{job_url(company, job_id)}/apply"


def list_jobs(company: str) -> list[Posting]:
    response = get(f"{_API_URL}/{company}", mode="json")
    if response.status_code != 200:
        raise ApplyError(f"Lever has no job list for {company}.")
    return [
        Posting(
            site="lever",
            company=company,
            id=job["id"],
            company_name="",
            title=" ".join(job["text"].split()),
            location=_location(job),
            # In milliseconds, which Pydantic recognises.
            posted=job["createdAt"],
            description=_description(job),
        )
        for job in response.json()
    ]


def read_company_name(company: str) -> str:
    # Some companies have job pages here but no page that lists them.
    response = get(f"{PAGES_URL}/{company}")
    title = re.search(r"<title>(.*?)</title>", response.text)
    return plain_text(title[1]) if title and response.is_success else company


def read_description(company: str, job_id: str) -> str:
    return _description(_read_job(company, job_id))


def read_form(company: str, job_id: str) -> Form:
    job = _read_job(company, job_id)
    response = get(form_url(company, job_id))
    if response.status_code != 200:
        raise ApplyError(
            "This company lists its jobs on Lever but takes applications only on its "
            "own site, which NextLeap can't fill."
        )
    try:
        return parse_form(company, job, response.text)
    except (KeyError, ValueError, TypeError) as exc:
        raise unreadable_form() from exc


def parse_form(company: str, job: dict, page: str) -> Form:
    start = page.index('id="application-form"')
    questions = []
    # Each question is a list item. A group of custom questions starts with a hidden
    # field that describes them.
    for item in re.split(r'(?=<li class="application-question)', page[start:]):
        if question := _standard_question(item):
            questions.append(question)
        for tag in _CONTROL.finditer(item):
            name = _attribute(tag[2], "name")
            if card := re.fullmatch(r"cards\[(.+)\]\[baseTemplate\]", name):
                questions += _card(card[1], json.loads(_attribute(tag[2], "value")))
    title = job["text"].strip()
    page_title = re.search(r"<title>(.*?)</title>", page)
    company_name = plain_text(page_title[1]).removesuffix(title) if page_title else ""
    return Form(
        job=Job(
            site="lever",
            company=company,
            id=job["id"],
            company_name=company_name.strip(" -") or company,
            title=title,
            location=_location(job),
        ),
        questions=questions,
    )


def wait_until_ready(page: Page) -> None:
    page.locator("#application-form").wait_for(timeout=20_000)
    page.wait_for_load_state("load", timeout=20_000)


def fill_question(page: Page, question: Question, values: list[str]) -> None:
    field = page.locator(f'[name="{question.field}"]:not([type="hidden"])')
    field.first.wait_for(state="attached", timeout=controls.WAIT_MS)
    if field.first.get_attribute("type") in ("radio", "checkbox"):
        # Each one's value is the text of its option.
        found = {box.get_attribute("value"): box for box in field.all()}
        for value in values:
            if value not in found:
                raise NotFilledError(f"This option isn't on the form: {value}")
            found[value].check(timeout=controls.WAIT_MS)
    elif question.kind == "choice":
        field.select_option(label=values[0], timeout=controls.WAIT_MS)
    elif question.kind == "search":
        # The page empties the field unless one of its suggestions is chosen.
        field.fill("")
        options = page.locator(".dropdown-location")
        controls.choose_typed(field, options, values[0], is_place=True)
        if not page.locator("#selected-location").input_value():
            raise NotFilledError(f"The form didn't accept: {values[0]}")
    else:
        controls.type_text(field, values[0])


def attach(page: Page, question: Question, file: FilePayload) -> None:
    field = page.locator(f'input[type="file"][name="{question.field}"]')
    field.set_input_files(file, timeout=controls.WAIT_MS)
    if question.id != "resume":
        return
    # The page reads the resume and fills in what it finds, so wait for the end of
    # that. The answers are filled in afterwards and replace its guesses.
    ended = page.locator(
        ".resume-upload-success .resume-upload-label, "
        ".resume-upload-failure .resume-upload-label"
    )
    ended.filter(visible=True).first.wait_for(timeout=30_000)


def is_submission(request: Request, job_id: str) -> bool:
    path = urlsplit(request.url).path
    return request.method == "POST" and path.endswith(f"/{job_id}/apply")


def outcome(response: Response) -> Literal["refused", "unknown"]:
    return "refused" if response.status >= 400 else "unknown"


def is_confirmation(address: SplitResult, job_id: str) -> bool:
    return address.path.endswith(f"/{job_id}/thanks")


def _read_job(company: str, job_id: str) -> dict:
    response = get(f"{_API_URL}/{company}/{job_id}")
    if response.status_code != 200:
        raise closed_job()
    return response.json()


def _location(job: dict) -> str:
    places = job["categories"]
    text = "; ".join(places.get("allLocations") or [places.get("location") or ""])
    if job.get("country") == "IN" and "india" not in text.lower():
        text = f"{text}, India".removeprefix(", ")
    return text


def _description(job: dict) -> str:
    lists = [f"{part['text']}\n{plain_lines(part['content'])}" for part in job["lists"]]
    return "\n".join([job["descriptionPlain"], *lists, job.get("additionalPlain", "")])


def _standard_question(item: str) -> Question | None:
    """Return one of Lever's own questions, or None for anything else."""
    tags = [tag[2] for tag in _CONTROL.finditer(item) if 'type="hidden"' not in tag[2]]
    name = _attribute(tags[0], "name") if tags else ""
    if not name or name.startswith("cards["):
        return None
    label = re.search(r'class="application-label[^"]*">(.*?)</div>', item, re.DOTALL)
    required = bool(label) and 'class="required"' in label[1]
    question = Question(
        id=name,
        label=_label(label[1]) if label else name,
        required=required,
        kind="other",
        field=name,
    )
    if name in _KNOWN:
        question.id, question.kind = _KNOWN[name]
    elif name.startswith("urls["):
        question.kind = "text"
    elif name == "opportunityLocationId":
        # The page doesn't mark it as required, but the company needs to know.
        question.id, question.required = "question_job_location", True
        question.kind = "choice"
        options = re.findall(r'<option value="[^"]+">(.*?)</option>', item)
        question.options = [plain_text(option) for option in options]
    elif not required:
        # Voluntary surveys and marketing, left for the user to see on the form.
        return None
    return question


def _card(id: str, card: dict) -> list[Question]:
    return [
        Question(
            id=f"question_{id}_{number}",
            label=_label(item["text"]),
            description=plain_text(item.get("description") or ""),
            required=bool(item.get("required")),
            kind=_CARD_KINDS.get(item["type"], "other"),
            options=[option["text"] for option in item.get("options") or []],
            field=f"cards[{id}][field{number}]",
        )
        for number, item in enumerate(card["fields"])
    ]


def _label(markup: str) -> str:
    return plain_text(markup).rstrip(" ✱*")


def _attribute(tag: str, name: str) -> str:
    match = re.search(rf'(?<![\w-]){name}="([^"]*)"', tag)
    return html.unescape(match[1]) if match else ""
