"""A practice company on every system, and the windows its forms open in."""

import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from os import getpid

from backend.apply import ashby, greenhouse, lever
from backend.checks.person import ROOT

_PORT = 8099
_ADDRESS = f"http://127.0.0.1:{_PORT}"
_REAL = {
    (module, name): getattr(module, name)
    for module, name in (
        (greenhouse, "FORM_URL"),
        (lever, "PAGES_URL"),
        (lever, "_API_URL"),
        (ashby, "PAGES_URL"),
        (ashby, "_FORM_URL"),
    )
}
TITLES = {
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
JOB_ID = "0a1b2c3d-1111-2222-3333-444455556666"
OTHER_TITLES = {"lever": "Lever Engineer", "ashby": "Ashby Engineer"}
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
    text = text.replace("Practice Co", f"Practice form {site}")
    # The same question on both forms.
    text = text.replace(
        "textarea&quot;,&quot;text&quot;:&quot;Expected fixed",
        "text&quot;,&quot;text&quot;:&quot;Current base",
    )
    text = text.replace(
        '"Number", "title": "Current CTC"', '"String", "title": "Current base pay"'
    )
    return text.replace("Backend Engineer", OTHER_TITLES[site])


class _PracticeCompany(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        token = re.search(r"token=([123])\b", self.path)
        if self.path == f"/v0/postings/lever-practice/{JOB_ID}":
            job = {
                "id": JOB_ID,
                "text": OTHER_TITLES["lever"],
                "categories": {"allLocations": ["Pune"]},
                "descriptionPlain": "Build APIs.",
                "lists": [],
            }
            self._send(200, json.dumps(job))
        elif self.path.endswith("/apply"):
            self._send(200, _practice_page("lever") + _SUBMIT_OTHER)
        elif self.path.endswith("/thanks"):
            self._send(200, "<title>Practice form sent</title>")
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
            text = text.replace("Backend Engineer", TITLES[number])
            text = text.replace("/jobs/1", f"/jobs/{number}")
            text = text.replace("token=1", f"token={number}")
            self._send(200, text + (_SUBMIT if number == "1" else ""))

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.endswith("/apply"):
            self._send(
                200, f"<script>location = '/lever-practice/{JOB_ID}/thanks'</script>"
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


def start_practice_company() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", _PORT), _PracticeCompany)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    greenhouse.FORM_URL = f"{_ADDRESS}/embed/job_app"


def use_real_sites() -> None:
    """From here on forms are the real ones, which may only be read."""
    for (module, name), address in _REAL.items():
        setattr(module, name, address)


def use_practice_lever_and_ashby() -> None:
    """From here on the real job lists of these systems can't be read."""
    lever.PAGES_URL = ashby.PAGES_URL = _ADDRESS
    lever._API_URL = f"{_ADDRESS}/v0/postings"
    ashby._FORM_URL = f"{_ADDRESS}/api/non-user-graphql?op=ApiJobPosting"


def _powershell(command: str) -> str:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def close_form_window() -> None:
    _powershell(
        "Get-Process msedge | Where-Object MainWindowTitle -match 'Practice form' | "
        "ForEach-Object { [void]$_.CloseMainWindow() }"
    )


def crash_form_window() -> None:
    """Stop only the form processes this check started, never the user's own."""
    _powershell(
        "$all = Get-CimInstance Win32_Process -Filter \"Name='python.exe'\";"
        f"$own = @($all | Where-Object {{ $_.ParentProcessId -eq {getpid()} -and "
        "$_.CommandLine -match 'apply.filler' });"
        "$own += @($all | Where-Object "
        "{ $own.ProcessId -contains $_.ParentProcessId });"
        "$own | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )
