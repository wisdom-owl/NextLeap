"""Fill real application forms with a made-up person. Nothing can be sent.

Usage: python -m backend.checks.real_forms [number of forms per system] [system]
       python -m backend.checks.real_forms [job links]
"""

import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from backend.apply import answers
from backend.apply.ashby import TEXTING_NOTE
from backend.apply.filler import Task, fill
from backend.apply.forms import ApplyError, Form, Question
from backend.apply.sites import SITES, find_job
from backend.checks.person import RESUME, empty_folder, make_profile, write_pdf
from backend.checks.report import Report
from backend.checks.stand_in import StandIn
from backend.jobs.search import Company, all_companies, load_search

# The names of the fields that Lever would receive, except the empty ones.
_LEVER_ANSWERS = """() => [...new FormData(document.getElementById("application-form"))]
    .filter(([, value]) => value.size || value.length).map(([name]) => name)"""


def _made_up(question: Question) -> list[str]:
    """Return any answer that fits, where the profile has none."""
    if question.kind == "choices" and len(question.options) > 2:
        return question.options[1:3]
    if question.options:
        return [question.options[-1]]
    if question.kind == "date":
        return ["2027-02-15"]
    is_number = question.kind == "number" or "year" in question.id
    return ["2020" if is_number else "Test answer"]


def _answer(form: Form) -> dict[str, list[str]]:
    prepared, _ = answers.prepare(form, make_profile(), RESUME, {}, True)
    found = {}
    for question in form.questions:
        answer = prepared[question.id]
        left_empty = answer.status == "form" or question.id.startswith("end-")
        if answer.values:
            found[question.id] = answer.values
        elif question.kind != "file" and not left_empty:
            found[question.id] = _made_up(question)
    return found


def _pick_forms(count: int, sites: list[str]) -> list[Form]:
    """Read the form of one job at each of some companies of these systems."""

    def read(company: Company) -> Form | None:
        site = SITES[company.site]
        try:
            jobs = site.list_jobs(company.id)
            return site.read_form(company.id, random.choice(jobs).id) if jobs else None
        except ApplyError as exc:
            print(f"skip {company.name}: {exc}")
            return None

    chosen: list[Company] = []
    for site in sites:
        companies = [c for c in all_companies(load_search()) if c.site == site]
        chosen += random.sample(companies, min(count, len(companies)))
    with ThreadPoolExecutor(4) as pool:
        forms = pool.map(read, chosen)
        return [form for form in forms if form]


def _check(browser: Browser, form: Form, resume: Path, report: Report) -> None:
    job, found = form.job, _answer(form)
    site = SITES[job.site]
    url = site.form_url(job.company, job.id)
    with browser.new_context() as context:
        stand_in = StandIn(context)
        page = context.new_page()
        page.goto(url)
        site.wait_until_ready(page)
        started = time.monotonic()
        task = Task(
            form=form,
            url=url,
            answers=found,
            resume=resume,
            resume_name="Asha_Rao_Resume.pdf",
        )
        result = fill(page, task)
        fields = {q.field for q in form.questions if q.id in found}
        lost: set[str] = set()
        if job.site == "lever":
            lost = fields - set(page.evaluate(_LEVER_ANSWERS))
        elif job.site == "ashby":
            page.wait_for_timeout(1000)
            lost = fields - stand_in.received.keys()
    seconds = time.monotonic() - started
    # The consent to text messages is always left to the user.
    problems = [p for p in result.problems if p.reason != TEXTING_NOTE]
    details = "; ".join(f"{p.question[:60]} ({p.reason})" for p in problems)
    details += f" Not received: {lost}" if lost else ""
    name = (
        f"{job.site} {job.company} {job.id}: {result.filled} answers in {seconds:.0f}s"
    )
    report.true(name, not details, details)


def main() -> int:
    arguments = sys.argv[1:] or ["3"]
    # The AI's drafts vary, and are checked apart from filling.
    answers.suggest_answers = lambda *_: {}
    report = Report()
    started = time.monotonic()
    with empty_folder() as folder, sync_playwright() as playwright:
        if arguments[0].isdigit():
            forms = _pick_forms(int(arguments[0]), arguments[1:] or list(SITES))
        else:
            jobs = [find_job(link) for link in arguments]
            forms = [SITES[site].read_form(*job) for site, *job in jobs]
        report.true("found forms to fill", bool(forms), "none could be read")
        resume = folder / "asha.pdf"
        write_pdf(resume)
        browser = playwright.chromium.launch(channel="msedge")
        for form in forms:
            try:
                _check(browser, form, resume, report)
            except PlaywrightError as exc:
                job = form.job
                name = f"{job.site} {job.company} {job.id}: page opens"
                report.true(name, False, str(exc).splitlines()[0])
        browser.close()
    print(f"{len(forms)} forms in {time.monotonic() - started:.0f}s")
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
