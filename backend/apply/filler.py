"""Fill an application form in a visible Edge window, and leave it to the user.

Runs as its own process, so the window stays open while the user reviews the form.
Nothing here presses Submit: only the user sends an application.
"""

import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from playwright.sync_api import (
    BrowserContext,
    FilePayload,
    Frame,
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
    add_application,
    close_window,
    confirm_applied,
    hold_window,
)
from backend.apply.controls import NotFilledError
from backend.apply.forms import Form, Job, Question, TemporaryError
from backend.apply.sites import SITES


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


def open_filled_form(task: Task) -> Result:
    """Open a window with the form filled in, and return once it is ready to review."""
    # A new group, so that stopping NextLeap doesn't close the user's form.
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
        subprocess, "CREATE_NO_WINDOW", 0
    )
    # Started with Windows, NextLeap runs in pythonw, which has no output to read.
    python = sys.executable.replace("pythonw.exe", "python.exe")
    process = subprocess.Popen(
        [python, "-m", "backend.apply.filler"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    if not process.stdin or not process.stdout:
        raise TemporaryError("Could not start filling the form. Try again.")
    # Through the process's input, so the answers are not written to another file.
    process.stdin.write(task.model_dump_json().encode())
    process.stdin.close()
    line = process.stdout.readline()
    try:
        result = Result.model_validate_json(line)
    except ValidationError as exc:
        raise TemporaryError(
            "The form window closed before it was filled. Try again."
        ) from exc
    if result.error:
        raise TemporaryError(result.error)
    return result


def fill(page: Page, task: Task) -> Result:
    """Fill every answered question, checking that each one was accepted."""
    result = Result()
    site = SITES[task.form.job.site]
    # Files first, because some pages fill in answers of their own from a resume.
    for question in sorted(task.form.questions, key=lambda q: q.kind != "file"):
        values = task.answers.get(question.id, [])
        if not values or question.kind == "consent":
            continue
        try:
            if question.kind == "file":
                _attach(page, question, task)
            else:
                site.fill_question(page, question, values)
            result.filled += 1
        except NotFilledError as exc:
            reason = str(exc)
        except PlaywrightError:
            reason = "It didn't respond."
        else:
            continue
        result.problems.append(Problem(question=question.label, reason=reason))
    return result


def _attach(page: Page, question: Question, task: Task) -> None:
    try:
        content = task.resume.read_bytes()
    except FileNotFoundError as exc:
        raise NotFilledError("Upload your resume on the Profile page.") from exc
    file: FilePayload = {
        "name": task.resume_name,
        "mimeType": "application/pdf",
        "buffer": content,
    }
    SITES[task.form.job.site].attach(page, question, file)


def watch_submission(
    context: BrowserContext, job: Job, on_applied: Callable[[], None]
) -> Callable[[], Literal["not_submitted", "unsure"]]:
    """Call `on_applied` when the form is confirmed as received.

    Returns a function that says how an unconfirmed form ended.
    """
    site = SITES[job.site]
    sent = False

    def note_request(request: Request) -> None:
        nonlocal sent
        if site.is_submission(request, job.id):
            sent = True

    def note_response(response: Response) -> None:
        nonlocal sent
        if not site.is_submission(response.request, job.id):
            return
        match site.outcome(response):
            case "applied":
                on_applied()
            case "refused":
                sent = False

    def note_address(frame: Frame) -> None:
        if site.is_confirmation(urlsplit(frame.url), job.id):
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
    outcome = watch_submission(page.context, job, lambda: confirm_applied(*key))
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
    SITES[task.form.job.site].wait_until_ready(page)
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
