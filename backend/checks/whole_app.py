"""Use the whole app in a browser, as a made-up person with a practice company.

Reads the real public job lists and uses the AI key. The application forms are a
practice page on this computer, so nothing is sent to a company.

Usage: python -m backend.checks.whole_app [folder for screenshots]
"""

import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from os import getpid
from pathlib import Path

import openpyxl
import uvicorn
from dotenv import load_dotenv
from playwright.sync_api import Page, sync_playwright

from backend.api.app import app
from backend.apply import ashby, greenhouse, lever
from backend.checks.person import ROOT, empty_folder, write_pdf
from backend.checks.report import Report
from backend.profile.build import PROFILE_PATH, load_profile
from backend.profile.schema import Role

_APP_PORT, _FORM_PORT = 8011, 8099
_APP = f"http://127.0.0.1:{_APP_PORT}"
_TITLES = {
    "1": "Backend Engineer",
    "2": "Senior Backend Developer",
    "3": "Data Analyst",
}
# Submits the first form by itself, as the user would after reviewing it.
_SUBMIT = """<script>
const wait = setInterval(() => {
  if (!document.getElementById("question_4").value) return
  clearInterval(wait)
  setTimeout(() => form.requestSubmit(), 9000)
}, 300)
</script>"""


# A practice job on each of the other systems.
_JOB_ID = "0a1b2c3d-1111-2222-3333-444455556666"
_OTHER_TITLES = {"lever": "Lever Engineer", "ashby": "Ashby Engineer"}
_SUBMIT_OTHER = """<script>
const waiting = setInterval(() => {
  if (!document.querySelector("[name=name], #_systemfield_name").value) return
  clearInterval(waiting)
  document.forms[0]?.setAttribute("novalidate", "")
  setTimeout(() => [...document.querySelectorAll("button")].at(-1).click(), 9000)
}, 300)
</script>"""


def _practice_page(site: str) -> str:
    page = ROOT / f"backend/tests/practice_{site}.html"
    text = page.read_text(encoding="utf-8")
    text = text.replace("Practice Co", f"{site} practice")
    return text.replace("Backend Engineer", _OTHER_TITLES[site])


class _PracticeCompany(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        token = re.search(r"token=([123])\b", self.path)
        if self.path == f"/v0/postings/lever-practice/{_JOB_ID}":
            job = {
                "id": _JOB_ID,
                "text": _OTHER_TITLES["lever"],
                "categories": {"allLocations": ["Pune"]},
                "descriptionPlain": "Build APIs.",
                "lists": [],
            }
            self._send(200, json.dumps(job))
        elif self.path.endswith("/apply"):
            self._send(200, _practice_page("lever") + _SUBMIT_OTHER)
        elif self.path.endswith("/thanks"):
            self._send(200, "<h1>Application submitted!</h1>")
        elif self.path.endswith(("/application", "/ashby-practice")):
            self._send(200, _practice_page("ashby") + _SUBMIT_OTHER)
        elif "confirmation" in self.path:
            self._send(200, "<title>Thank you</title><h1>Thank you for applying</h1>")
        elif not token:
            self._send(404, "")
        else:
            number = token[1]
            page = ROOT / "backend/tests/practice_form.html"
            text = page.read_text(encoding="utf-8")
            text = text.replace("Backend Engineer", _TITLES[number])
            text = text.replace("/jobs/1", f"/jobs/{number}")
            text = text.replace("token=1", f"token={number}")
            self._send(200, text + (_SUBMIT if number == "1" else ""))

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.endswith("/apply"):
            self._send(
                200, f"<script>location = '/lever-practice/{_JOB_ID}/thanks'</script>"
            )
        elif self.path.endswith("op=ApiJobPosting"):
            page = _practice_page("ashby")
            job = re.search(r'json">(.*?)</script>', page, re.DOTALL)[1]
            self._send(200, f'{{"data": {{"jobPosting": {job}}}}}')
        elif "op=ApiSubmit" in self.path:
            result = {"applicationFormResult": {"__typename": "FormSubmitSuccess"}}
            self._send(200, json.dumps({"data": {"submit": result}}))
        else:
            self._send(200, "ok")

    def _send(self, status: int, text: str) -> None:
        self.send_response(status)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())

    def log_message(self, *_: object) -> None:
        pass


def _start_servers() -> None:
    forms = ThreadingHTTPServer(("127.0.0.1", _FORM_PORT), _PracticeCompany)
    threading.Thread(target=forms.serve_forever, daemon=True).start()
    greenhouse.FORM_URL = f"http://127.0.0.1:{_FORM_PORT}/embed/job_app"
    config = uvicorn.Config(app, host="127.0.0.1", port=_APP_PORT, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return
        time.sleep(0.1)
    raise SystemExit(f"Port {_APP_PORT} is in use. Close the program using it.")


def _powershell(command: str) -> str:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _close_form_window() -> None:
    _powershell(
        "Get-Process msedge | Where-Object MainWindowTitle -match 'Practice form' | "
        "ForEach-Object { [void]$_.CloseMainWindow() }"
    )


def _crash_form_window() -> None:
    """Stop only the form processes this check started, never the user's own."""
    _powershell(
        "$all = Get-CimInstance Win32_Process -Filter \"Name='python.exe'\";"
        f"$own = @($all | Where-Object {{ $_.ParentProcessId -eq {getpid()} -and "
        "$_.CommandLine -match 'apply.filler' });"
        "$own += @($all | Where-Object "
        "{ $own.ProcessId -contains $_.ParentProcessId });"
        "$own | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )


def _open(page: Page, name: str) -> None:
    page.get_by_role("link", name=name, exact=True).click()


def _check_profile(page: Page, report: Report) -> None:
    page.goto(_APP)
    page.locator("input[type=file]").set_input_files("asha.pdf")
    page.get_by_role(
        "button", name=re.compile("upload|read|replace", re.I)
    ).first.click()
    page.get_by_role("heading", name="Your details").wait_for(timeout=60_000)
    page.get_by_label("Notice period").fill("60")
    page.get_by_label("Current CTC").fill("12")
    page.get_by_role("button", name="Save").click()
    page.get_by_text("Saved.").wait_for()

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


def _check_jobs(page: Page, report: Report) -> None:
    _open(page, "Jobs")
    page.reload()
    page.get_by_role("button", name="Find jobs").click()
    heading = page.get_by_role("heading", name=re.compile("jobs? suits? you"))
    heading.wait_for(timeout=90_000)
    before = int(heading.inner_text().split()[0])
    print(f"     {heading.inner_text()}")
    report.true("jobs found", before > 0, "none")
    page.get_by_role("button", name=re.compile("^Hide:")).first.click()
    page.get_by_role("button", name="Show hidden jobs (1)").wait_for()
    page.reload()
    page.get_by_role("button", name="Show hidden jobs (1)").wait_for()
    report.same(
        "hidden job stays away", int(heading.inner_text().split()[0]), before - 1
    )


def _read_form(page: Page, number: int) -> str:
    return _read_link(page, f"https://job-boards.greenhouse.io/practice/jobs/{number}")


def _read_link(page: Page, link: str) -> str:
    """Read a practice form. Returns the warning, or nothing if the form opened."""
    _open(page, "Apply")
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
    return {
        row.locator("td").nth(1).inner_text(): row.locator("select").evaluate(
            "list => list.selectedOptions[0].text"
        )
        for row in page.locator("tbody tr").all()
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
    first, second, third = _TITLES.values()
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
    _close_form_window()
    _wait_for(page, report, "closed unsent", second, "Not submitted")

    report.true("different role warned", bool(_read_form(page, 3)), "no warning")
    _continue(page, third)
    _crash_form_window()
    _wait_for(page, report, "lost track", third, "Not sure")

    # The real job lists have been read by now, so these can point here.
    practice = f"http://127.0.0.1:{_FORM_PORT}"
    lever.PAGES_URL = ashby.PAGES_URL = practice
    lever._API_URL = f"{practice}/v0/postings"
    ashby._FORM_URL = f"{practice}/api/non-user-graphql?op=ApiJobPosting"
    for site, host in (("lever", lever.HOST), ("ashby", ashby.HOST)):
        warning = _read_link(page, f"https://{host}/{site}-practice/{_JOB_ID}")
        report.same(f"{site} form opens", warning, "")
        _fill_form(page)
        problems = page.locator(".notice li").all_inner_texts()
        expected = [ashby.TEXTING_NOTE] if site == "ashby" else []
        report.same(
            f"{site} form filled", [p.split(": ")[-1] for p in problems], expected
        )
        _wait_for(page, report, f"{site} submitted", _OTHER_TITLES[site], "Applied")

    with page.expect_download() as download:
        page.get_by_role("link", name="Download Excel").click()
    download.value.save_as("list.xlsx")
    book = openpyxl.load_workbook("list.xlsx")
    report.same("rows in Excel", book.active.max_row, 6)
    book.close()


def _check_phone_width(page: Page, report: Report, pictures: Path | None) -> None:
    for name in ("Profile", "Jobs", "Apply", "Applications"):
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
        for check in (_check_profile, _check_jobs, _check_applying):
            check(page, report)
        _check_phone_width(page, report, pictures)
        report.same("errors in the browser", errors, [])
        browser.close()
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
