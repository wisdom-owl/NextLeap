"""Use the whole app in a browser, as a made-up person with a practice company.

Reads the real public job lists and uses the AI key. The application forms are a
practice page on this computer, so nothing is sent to a company. Only the nightly run
at the end reads two real forms, and it never opens one.

Usage: python -m backend.checks.whole_app [folder for screenshots]
"""

import json
import re
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

import openpyxl
import uvicorn
from dotenv import load_dotenv
from playwright.sync_api import Locator, Page, sync_playwright

from backend.alerts import jobs as alert_jobs
from backend.api.app import app
from backend.apply import ashby
from backend.apply.forms import SiteName
from backend.checks.person import ROOT, empty_folder, write_pdf
from backend.checks.practice import (
    JOB_ID,
    OTHER_TITLES,
    TITLES,
    close_form_window,
    crash_form_window,
    start_practice_company,
    use_practice_lever_and_ashby,
    use_real_sites,
)
from backend.checks.report import Report
from backend.jobs.search import FoundJob, change_search
from backend.nightly import run as nightly
from backend.profile.build import PROFILE_PATH, load_profile
from backend.profile.schema import Role

_APP_PORT = 8011
_APP = f"http://127.0.0.1:{_APP_PORT}"


def _start_servers() -> None:
    start_practice_company()
    config = uvicorn.Config(app, host="127.0.0.1", port=_APP_PORT, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return
        time.sleep(0.1)
    raise SystemExit(f"Port {_APP_PORT} is in use. Close the program using it.")


def _open(page: Page, name: str) -> None:
    pages = page.get_by_role("navigation")
    pages.get_by_role("link", name=name, exact=True).click()


def _check_profile(page: Page, report: Report) -> None:
    page.goto(_APP)
    page.locator("input[type=file]").set_input_files("asha.pdf")
    page.get_by_role(
        "button", name=re.compile("upload|read|replace", re.I)
    ).first.click()
    page.get_by_role("heading", name="Your details").wait_for(timeout=60_000)
    shown = page.get_by_text("Current resume: asha.pdf")
    report.same("resume's name shown", shown.count(), 1)
    page.get_by_label("Notice period").fill("60")
    pay = page.get_by_label("Current CTC")
    pay.fill("12")
    pay.hover()
    for _ in range(3):
        page.mouse.wheel(0, 100)
        page.wait_for_timeout(100)
    report.same("scrolling keeps the pay", pay.input_value(), "12")
    page.get_by_label("Add a role").fill("Frontend Engineer")
    page.get_by_role("button", name="Add", exact=True).click()
    rating = page.locator(".match").or_(page.get_by_role("alert"))
    rating.first.wait_for(timeout=60_000)
    report.true("added role rated", " match" in rating.inner_text(), "no rating")
    page.get_by_role("button", name="Save").click()
    page.get_by_text("Saved.").wait_for()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download for AutoInternship").click()
    backup = json.loads(download.value.path().read_text(encoding="utf-8"))
    report.same("backup for the extension", backup["startDate"], "60 days")

    profile = load_profile(PROFILE_PATH)
    report.same("resume read: name", profile.personal.name, "Asha Rao")
    report.same("resume read: jobs", len(profile.resume.experience), 1)
    report.same("details saved", profile.details.notice_period_days, 60)
    # Fixed roles, so that the search gives the same result every time.
    profile.search.roles = [
        Role(
            title="Software Engineer",
            similar_titles=["Backend Engineer", "Python Developer"],
            added_by="you",
        )
    ]
    PROFILE_PATH.write_text(profile.model_dump_json(), encoding="utf-8")


def _practice_alert() -> EmailMessage:
    """Return an email as Indeed sends it, with a job that suits the person."""
    title = load_profile(PROFILE_PATH).search.roles[0].title
    alert = EmailMessage()
    alert["Date"] = format_datetime(datetime.now(UTC))
    alert.set_content(
        f"Hi Asha,\n\n{title}\nPractice Alert Company\nPune, Maharashtra\n\n"
        "View job: https://cts.indeed.com/practice\n"
    )
    return alert


def _check_jobs(page: Page, report: Report) -> None:
    # Instead of the user's own inbox.
    alert_jobs.read_alerts = lambda since, senders: [_practice_alert()]
    _open(page, "Jobs")
    page.reload()
    page.get_by_role("button", name="Find jobs").click()
    heading = page.get_by_role("heading", name=re.compile("jobs? suits? you"))
    # It reads the job lists of every company NextLeap knows.
    heading.wait_for(timeout=600_000)
    before = int(heading.inner_text().split()[0])
    print(f"     {heading.inner_text()}")
    links = page.get_by_role("heading", name=re.compile("^Link only"))
    report.true("link-only jobs found", links.count() == 1, "none")
    listed = page.request.get(f"{_APP}/api/jobs").json()["links"]
    companies = {link["company_name"] for link in listed}
    report.true(
        "job of an alert found", "Practice Alert Company" in companies, "missing"
    )
    page.get_by_role("button", name="on other sites").click()
    page.wait_for_timeout(500)
    in_view = links.evaluate(
        "h => h.getBoundingClientRect().top >= 0"
        " && h.getBoundingClientRect().bottom <= innerHeight"
    )
    report.true("goes to the link-only jobs", in_view, "not in view")
    report.true("jobs found", before > 0, "none")
    company = page.get_by_role("button", name=re.compile("^Hide company:")).first
    name = company.get_attribute("aria-label").removeprefix("Hide company: ")
    page.get_by_label("Find a company").fill(name.split(",")[0])
    showing = page.get_by_text(re.compile("^Showing "))
    count = int(showing.inner_text().split()[1])
    report.true("company found by name", 0 < count < before, showing.inner_text())
    page.get_by_label("Find a company").fill("")
    page.get_by_role("button", name=re.compile("^Hide:")).first.click()
    page.get_by_role("button", name="Show hidden jobs (1)").wait_for()
    page.reload()
    page.get_by_role("button", name="Show hidden jobs (1)").wait_for()
    report.same(
        "hidden job stays away", int(heading.inner_text().split()[0]), before - 1
    )


def _check_hiding_a_company(page: Page, report: Report) -> None:
    heading = page.get_by_role("heading", name=re.compile("jobs? suits? you"))
    before = heading.inner_text()
    page.get_by_role("button", name=re.compile("^Hide company:")).first.click()
    page.get_by_text("Hidden companies (2)").click()
    report.true("company hidden", heading.inner_text() != before, "still there")
    employer = page.get_by_text("Acme Labs (you work here)")
    report.same("employer hidden", employer.count(), 1)
    page.get_by_role("button", name=re.compile("^Show again:")).last.click()
    page.get_by_text("Hidden companies (1)").wait_for()
    report.same("company shown again", heading.inner_text(), before)


def _check_copying(page: Page, report: Report) -> None:
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    with page.expect_popup() as opened:
        page.get_by_role("button", name="Copy my details").click()
    window = opened.value
    window.get_by_label("Find a detail").fill("email")
    button = window.get_by_role("button", name="Copy Email, Contact")
    button.click()
    button.get_by_text("Copied").wait_for()
    copied = window.evaluate("navigator.clipboard.readText()")
    report.same("detail copied", copied, "asha@example.com")
    window.close()


def _read_form(page: Page, number: int) -> str:
    """Read a practice form. Returns the warning, or nothing if the form opened."""
    _open(page, "Apply")
    link = f"https://job-boards.greenhouse.io/practice/jobs/{number}"
    page.get_by_label("Job link", exact=True).fill(link)
    page.get_by_role("button", name="Read form").click()
    page.get_by_role("button", name="Reading").wait_for(state="hidden", timeout=40_000)
    alert = page.get_by_role("alert")
    page.get_by_role("button", name="Fill form").or_(alert).first.wait_for()
    return alert.inner_text() if alert.count() else ""


def _continue(page: Page, title: str) -> None:
    page.get_by_role("button", name="Continue anyway").click()
    page.get_by_role("heading", name=title, exact=True).wait_for(timeout=40_000)
    _fill_form(page)


def _fill_form(page: Page) -> None:
    page.get_by_role("button", name="Fill form").click()
    page.get_by_role("heading", name="The form is open").wait_for(timeout=60_000)


def _statuses(page: Page) -> dict[str, str]:
    _open(page, "Applications")
    page.wait_for_timeout(700)
    status = page.get_by_label(re.compile("^Status of"))
    return {
        row.locator("td").nth(1).inner_text(): row.locator(status).evaluate(
            "list => list.selectedOptions[0].text"
        )
        for row in page.locator("tbody tr").filter(has=status).all()
    }


def _wait_for(page: Page, report: Report, name: str, job: str, status: str) -> None:
    """Give a form's window time to change the job's status."""
    for _ in range(20):
        if (found := _statuses(page).get(job)) == status:
            break
        page.reload()
        time.sleep(0.5)
    report.same(name, found, status)


def _check_applying(page: Page, report: Report) -> None:
    first, second, third = TITLES.values()
    report.same("first form opens", _read_form(page, 1), "")
    page.get_by_label("Current fixed pay").fill("10")
    page.get_by_label("Current variable pay").fill("2")
    page.get_by_label("A map").check()
    _fill_form(page)
    report.same("form open", _statuses(page).get(first), "Form open")
    _wait_for(page, report, "submitted", first, "Applied")
    report.true("same job refused", bool(_read_form(page, 1)), "the form opened")

    report.true("same company warned", bool(_read_form(page, 2)), "no warning")
    _continue(page, second)
    close_form_window()
    _wait_for(page, report, "closed unsent", second, "Not submitted")

    report.true("different role warned", bool(_read_form(page, 3)), "no warning")
    _continue(page, third)
    crash_form_window()
    _wait_for(page, report, "lost track", third, "Not sure")


def _batch_row(page: Page, title: str) -> Locator:
    link = page.get_by_role("link", name=title, exact=True)
    return page.locator(".roles > li", has=link)


def _batch_status(page: Page, title: str) -> str:
    return _batch_row(page, title).locator("strong").last.inner_text()


def _wait_for_batch(
    page: Page, report: Report, name: str, title: str, status: str
) -> None:
    for _ in range(120):
        if (found := _batch_status(page, title)) == status:
            break
        page.wait_for_timeout(500)
    report.same(name, found, status)


def _fill_in_the_rest(page: Page) -> None:
    """Answer what this check doesn't look at, as the user would."""
    answers = []
    for shared in page.request.get(f"{_APP}/api/batch").json()["questions"]:
        question = shared["question"]
        if question["label"] == "Current base pay":
            continue
        made_up = {"date": "2027-02-15", "number": "60"}.get(question["kind"], "Test")
        values = question["options"][:1] or [made_up]
        answers.append({"places": shared["places"], "values": values})
    page.request.put(f"{_APP}/api/batch/answers", data=answers)


def _check_batch(page: Page, report: Report) -> None:
    use_practice_lever_and_ashby()
    second = list(TITLES.values())[1]
    sites: list[tuple[SiteName, str, str, str]] = [
        ("greenhouse", "practice", "2", second),
        ("lever", "lever-practice", JOB_ID, OTHER_TITLES["lever"]),
        ("ashby", "ashby-practice", JOB_ID, OTHER_TITLES["ashby"]),
    ]
    with change_search() as saved:
        saved.jobs = [
            FoundJob(
                site=site,
                company=company,
                id=id,
                company_name="Practice Co" if site == "greenhouse" else company,
                title=title,
                location="Pune, India",
                posted=datetime.now(UTC),
            )
            for site, company, id, title in sites
        ]
    _open(page, "Jobs")
    button = page.get_by_role("button", name=re.compile(r"^Prepare \d+ forms?$"))
    page.get_by_role("button", name="Prepare 2 forms").wait_for()
    # Not ticked by itself, because of the earlier application.
    page.get_by_label(f"Prepare: {second}").check()
    button.click()

    lever_job, ashby_job = OTHER_TITLES.values()
    page.get_by_role("link", name=lever_job, exact=True).wait_for()
    _wait_for_batch(page, report, "repeat refused", second, "Couldn't prepare or open")
    for title in (lever_job, ashby_job):
        _wait_for_batch(page, report, f"prepared {title}", title, "Needs you")
    _fill_in_the_rest(page)
    report.same("asked once", page.get_by_label("Current base pay").count(), 1)
    page.get_by_label("Current base pay").fill("12")
    page.get_by_role("button", name="Save answers").click()
    for title in (lever_job, ashby_job):
        _wait_for_batch(page, report, f"ready {title}", title, "Ready")

    page.get_by_role("button", name=f"Skip: {lever_job}").click()
    page.get_by_role("button", name="Start reviewing").click()
    _wait_for_batch(page, report, "first form opens", ashby_job, "Form open")
    problems = _batch_row(page, ashby_job).locator(".notice li").all_inner_texts()
    left = [text.split(": ")[-1] for text in problems]
    report.same("first form filled", left, [ashby.TEXTING_NOTE])
    report.same("skipped", _batch_status(page, lever_job), "Skipped")
    page.get_by_role("button", name=f"Put back: {lever_job}").click()
    _wait_for_batch(page, report, "first form submitted", ashby_job, "Applied")
    close_form_window()
    _wait_for_batch(page, report, "next opens by itself", lever_job, "Form open")
    problems = _batch_row(page, lever_job).locator(".notice li").all_inner_texts()
    report.same("next form filled", problems, [])
    _wait_for_batch(page, report, "next form submitted", lever_job, "Applied")
    close_form_window()


def _check_excel(page: Page, report: Report) -> None:
    _open(page, "Applications")
    page.get_by_label(re.compile("^Reply for")).first.select_option("Interview")
    page.get_by_text(re.compile("^1 interview, ")).wait_for()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download Excel").click()
    download.value.save_as("list.xlsx")
    book = openpyxl.load_workbook("list.xlsx")
    report.same("rows in Excel", book.active.max_row, 6)
    replies = [cell.value for cell in book.active["E"]]
    report.same("reply in Excel", replies.count("Interview"), 1)
    book.close()


def _check_report(page: Page, report: Report) -> None:
    # Enough to see that it works, without using up the AI's free limit.
    nightly.BATCH_SIZE = 2
    # It would read thousands of job lists.
    nightly.update_companies = lambda now: None
    use_real_sites()
    _open(page, "Report")
    page.get_by_label("Run every night").check()
    soon = datetime.now() + timedelta(minutes=1)
    page.get_by_label("Time", exact=True).fill(f"{soon:%H:%M}")
    page.get_by_role("button", name="Save").click()
    page.get_by_text("Next run:").wait_for()
    page.get_by_role("heading", name=re.compile("^Report of")).wait_for(timeout=900_000)

    [entry] = page.request.get(f"{_APP}/api/nightly").json()["reports"]
    found = page.request.get(f"{_APP}/api/reports/{entry['name']}").json()
    first, second, third = TITLES.values()
    for name, titles in {
        "applied": {first, *OTHER_TITLES.values()},
        "not_applied": {second},
        "unsure": {third},
    }.items():
        report.same(f"report: {name}", {line["title"] for line in found[name]}, titles)
    report.same("report: problems", found["problems"], [])
    report.same("report: forms prepared", len(found["prepared"]), 2)
    applied = page.get_by_role("heading", name="Applied (3)", exact=True)
    report.same("report shown", applied.count(), 1)


def _check_phone_width(page: Page, report: Report, pictures: Path | None) -> None:
    for name in ("Profile", "Jobs", "Batch", "Apply", "Applications", "Report"):
        for width in (1100, 390):
            page.set_viewport_size({"width": width, "height": 850})
            _open(page, name)
            page.wait_for_timeout(500)
            if pictures:
                page.screenshot(path=pictures / f"{name.lower()}-{width}.png")
        wide = "document.documentElement.scrollWidth > innerWidth"
        report.same(f"{name} fits a phone", page.evaluate(wide), False)


def main() -> int:
    pictures = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    if pictures:
        pictures.mkdir(parents=True, exist_ok=True)
    load_dotenv(ROOT / "backend/.env")
    report = Report()
    with empty_folder() as folder, sync_playwright() as playwright:
        write_pdf(folder / "asha.pdf")
        _start_servers()
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1100, "height": 850})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        for check in (
            _check_profile,
            _check_jobs,
            _check_hiding_a_company,
            _check_copying,
            _check_applying,
            _check_batch,
            _check_excel,
            _check_report,
        ):
            check(page, report)
        _check_phone_width(page, report, pictures)
        report.same("errors in the browser", errors, [])
        browser.close()
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
