"""Fill an application form in a visible Edge window, and leave it to the user.

Runs as its own process, so the window stays open while the user reviews the form.
Nothing here presses Submit: only the user sends an application.
"""

import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from playwright.sync_api import (
    BrowserContext,
    Frame,
    Locator,
    Page,
    Playwright,
    Request,
    Response,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError
from pydantic import BaseModel, ValidationError

from backend.applications.store import (
    Application,
    ApplicationsError,
    add_open,
    close_window,
    confirm_applied,
    hold_window,
)
from backend.apply.greenhouse import ApplyError, Form, Job, Question
from backend.profile.words import plain_words

_WAIT_MS = 6_000
# Long lists are searched by typing, because only their start is loaded.
_TYPE_ABOVE = 20
# React, which runs the form, marks the parts of the page it has taken over.
_HAS_SCRIPTS = """() => Object.keys(document.querySelector("#application-form"))
    .some((key) => key.startsWith("__react"))"""


class Task(BaseModel):
    form: Form
    url: str
    answers: dict[str, list[str]]
    resume: Path
    # What the company sees as the name of the file.
    resume_name: str


class Problem(BaseModel):
    """A question that could not be filled, for the user to complete."""

    question: str
    reason: str


class Result(BaseModel):
    filled: int = 0
    problems: list[Problem] = []
    error: str = ""


class _NotFilledError(Exception):
    """One field could not be filled. The message is safe to show."""


def open_filled_form(task: Task) -> Result:
    """Open a window with the form filled in, and return once it is ready to review."""
    # A new group, so that stopping NextLeap doesn't close the user's form.
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
        subprocess, "CREATE_NO_WINDOW", 0
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "backend.apply.filler"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    if not process.stdin or not process.stdout:
        raise ApplyError("Could not start filling the form. Try again.")
    # Through the process's input, so the answers are not written to another file.
    process.stdin.write(task.model_dump_json().encode())
    process.stdin.close()
    line = process.stdout.readline()
    try:
        result = Result.model_validate_json(line)
    except ValidationError as exc:
        raise ApplyError(
            "The form window closed before it was filled. Try again."
        ) from exc
    if result.error:
        raise ApplyError(result.error)
    return result


def wait_until_ready(page: Page) -> None:
    """Wait for the form's scripts. Answers filled in earlier would be lost."""
    page.locator("#application-form").wait_for(timeout=20_000)
    page.wait_for_function(_HAS_SCRIPTS, timeout=20_000)


def fill(page: Page, task: Task) -> Result:
    """Fill every answered question, checking that each one was accepted."""
    result = Result()
    for question in task.form.questions:
        values = task.answers.get(question.id, [])
        if not values or question.kind == "consent":
            continue
        try:
            if question.kind == "file":
                _attach(page, question, task)
            else:
                _fill_question(page, question, values)
            result.filled += 1
        except _NotFilledError as exc:
            reason = str(exc)
        except PlaywrightError:
            reason = "It didn't respond."
        else:
            continue
        result.problems.append(Problem(question=question.label, reason=reason))
    return result


def _fill_question(page: Page, question: Question, values: list[str]) -> None:
    boxes = page.locator(f'input[type="checkbox"][id^="{question.id}_"]')
    field = page.locator(f'[id="{question.id}"]')
    # Lists of checkboxes come in a group that has the question's id.
    field.or_(boxes).first.wait_for(state="attached", timeout=_WAIT_MS)
    if boxes.count():
        for value in values:
            _tick(page, boxes, value)
    elif field.get_attribute("role") == "combobox":
        for value in values:
            _choose(page, question, field, value)
    else:
        _type(question, field, values[0])


def _type(question: Question, field: Locator, value: str) -> None:
    if question.id == "phone":
        # The country next to it already gives the code.
        value = re.sub(r"^\+91[\s-]*", "", value)
    field.fill(value, timeout=_WAIT_MS)
    shown = field.input_value()
    if question.id == "phone":
        shown, value = (re.sub(r"\D", "", text) for text in (shown, value))
        accepted = shown.endswith(value)
    else:
        accepted = shown.split() == value.split()
    if not accepted:
        raise _NotFilledError(f"The form changed it to: {shown or 'nothing'}")


def _tick(page: Page, boxes: Locator, value: str) -> None:
    for box in boxes.all():
        label = page.locator(f'label[for="{box.get_attribute("id")}"]')
        if plain_words(label.inner_text()) == plain_words(value):
            box.check(timeout=_WAIT_MS)
            return
    raise _NotFilledError(f"This option isn't on the form: {value}")


def _choose(page: Page, question: Question, field: Locator, value: str) -> None:
    field.click(timeout=_WAIT_MS)
    if question.kind == "search" or len(question.options) > _TYPE_ABOVE:
        # Places are found by city; the rest of the text picks the right one.
        is_place = question.id == "candidate-location"
        field.press_sequentially(value.split(",")[0] if is_place else value, delay=20)
    options = page.locator(".select__option")
    match = _find_option(options, question, value)
    if match is None:
        field.press("Escape")
        raise _NotFilledError(f"This option isn't in the list: {value}")
    match.click(timeout=_WAIT_MS)
    control = page.locator(".select__control").filter(has=field)
    if not control.locator(".select__single-value, .select__multi-value").count():
        raise _NotFilledError(f"The form didn't accept: {value}")


def _find_option(options: Locator, question: Question, value: str) -> Locator | None:
    """Wait for a matching option, as some lists load while typing."""
    for _ in range(_WAIT_MS // 200):
        for index, text in enumerate(options.all_inner_texts()):
            if _matches(text, question, value):
                return options.nth(index)
        options.page.wait_for_timeout(200)
    return None


def _matches(option: str, question: Question, value: str) -> bool:
    if question.id == "country":
        # "India +91"
        option = re.sub(r"\s*\+[\d\s-]+$", "", option)
    if question.id == "candidate-location":
        # "Pune, Maharashtra, India" is the "Pune, India" of a resume.
        parts = [plain_words(part) for part in value.split(",")]
        shown = [plain_words(part) for part in option.split(",")]
        return parts[0] == shown[0] and set(parts) <= set(shown)
    return plain_words(option) == plain_words(value)


def _attach(page: Page, question: Question, task: Task) -> None:
    field = page.locator(f'input[type="file"][id="{question.id}"]')
    try:
        content = task.resume.read_bytes()
    except FileNotFoundError as exc:
        raise _NotFilledError("Upload your resume on the Profile page.") from exc
    file = {
        "name": task.resume_name,
        "mimeType": "application/pdf",
        "buffer": content,
    }
    field.set_input_files(file, timeout=_WAIT_MS)
    # The form shows the file's name once it has the file.
    group = page.locator(f'[aria-labelledby="upload-label-{question.id}"]')
    shown = group.get_by_text(task.resume_name)
    try:
        shown.first.wait_for(timeout=20_000)
    except PlaywrightError as exc:
        raise _NotFilledError("Attach your resume yourself.") from exc


def watch_submission(
    context: BrowserContext, job_id: str, on_applied: Callable[[], None]
) -> Callable[[], Literal["not_submitted", "unsure"]]:
    """Call `on_applied` when the form is confirmed as received.

    Returns a function that says how an unconfirmed form ended.
    """
    sent = False

    def is_submission(request: Request) -> bool:
        path = urlsplit(request.url).path
        return request.method == "POST" and path.endswith(f"/jobs/{job_id}")

    def note_request(request: Request) -> None:
        nonlocal sent
        if is_submission(request):
            sent = True

    def note_response(response: Response) -> None:
        nonlocal sent
        # Refused, for example because of the CAPTCHA, so nothing was submitted.
        if response.status >= 400 and is_submission(response.request):
            sent = False

    def note_address(frame: Frame) -> None:
        address = urlsplit(frame.url)
        is_this_job = f"token={job_id}" in address.query.split("&") or (
            f"/jobs/{job_id}/" in address.path
        )
        if address.path.endswith("/confirmation") and is_this_job:
            on_applied()

    def watch_page(page: Page) -> None:
        page.on("framenavigated", note_address)

    context.on("request", note_request)
    context.on("response", note_response)
    context.on("page", watch_page)
    for page in context.pages:
        watch_page(page)
    return lambda: "unsure" if sent else "not_submitted"


def _review(page: Page, job: Job) -> None:
    """Record what the user does with the form until its window is closed."""
    key = (job.company, job.id)
    outcome = watch_submission(page.context, job.id, lambda: confirm_applied(*key))
    try:
        while page.context.pages:
            page.context.pages[0].wait_for_event("close", timeout=0)
    except PlaywrightError:
        pass  # The whole browser was closed.
    finally:
        close_window(*key, outcome())


def _open_and_fill(playwright: Playwright, task: Task) -> tuple[Page, Result]:
    browser = playwright.chromium.launch(
        channel="msedge", headless=False, args=["--start-maximized"]
    )
    page = browser.new_context(no_viewport=True).new_page()
    page.goto(task.url, timeout=30_000)
    wait_until_ready(page)
    return page, fill(page, task)


def _explain(error: PlaywrightError) -> str:
    if "is not found" in str(error) or "Executable doesn't exist" in str(error):
        return "Microsoft Edge wasn't found. NextLeap needs it to fill forms."
    return "The form didn't open. Check your internet and try again."


def main() -> int:
    task = Task.model_validate_json(sys.stdin.buffer.read())
    job = task.form.job
    try:
        with hold_window(job.company, job.id), sync_playwright() as playwright:
            page, result = _open_and_fill(playwright, task)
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
            print(result.model_dump_json(), flush=True)
            _review(page, job)
    # Nobody reads these once the form is filled and the first line is printed.
    except ApplicationsError as exc:
        print(Result(error=str(exc)).model_dump_json(), flush=True)
    except PlaywrightError as exc:
        print(Result(error=_explain(exc)).model_dump_json(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
