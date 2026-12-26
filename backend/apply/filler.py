"""Fill an application form in a visible Edge window, and leave it to the user.

Runs as its own process, so the window stays open while the user reviews the form.
Nothing here presses Submit: only the user sends an application.
"""

import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, sync_playwright
from pydantic import BaseModel, ValidationError

from backend.apply.facts import plain_words
from backend.apply.greenhouse import ApplyError, Form, Question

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


def _wait_until_closed(page: Page) -> None:
    context = page.context
    while context.pages:
        context.pages[0].wait_for_event("close", timeout=0)


def main() -> int:
    task = Task.model_validate_json(sys.stdin.buffer.read())
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel="msedge", headless=False, args=["--start-maximized"]
            )
            page = browser.new_context(no_viewport=True).new_page()
            page.goto(task.url, timeout=30_000)
            wait_until_ready(page)
            result = fill(page, task)
            print(result.model_dump_json(), flush=True)
            _wait_until_closed(page)
    except PlaywrightError as exc:
        if "is not found" in str(exc) or "Executable doesn't exist" in str(exc):
            error = "Microsoft Edge wasn't found. NextLeap needs it to fill forms."
        else:
            error = (
                "The form didn't open. Check your internet connection and try again."
            )
        # Ignored if the form was already filled and the window has just closed.
        print(Result(error=error).model_dump_json(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
