"""The web API, which also serves the built frontend."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, computed_field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.alerts.jobs import find_alert_jobs
from backend.applications.excel import to_excel
from backend.applications.repeat import RepeatError
from backend.applications.replies import ReplyGroup, compare_replies
from backend.applications.store import (
    Applications,
    ApplicationsError,
    Limits,
    Reply,
    load_applications,
    set_limits,
    set_reply,
    set_status,
)
from backend.apply.autointernship import to_autointernship
from backend.apply.copying import DetailGroup, list_details
from backend.apply.filler import Result
from backend.apply.forms import ApplyError, SiteName
from backend.apply.saved import ANSWERS_PATH, load_answers
from backend.apply.session import PreparedForm, open_form, prepare_form
from backend.apply.sites import find_job
from backend.batch.prepare import start_workers
from backend.batch.store import (
    BATCH_SIZE,
    BatchError,
    BatchView,
    SharedAnswer,
    add_jobs,
    change_batch,
    give_answers,
    load_batch,
    prepare_again,
    remove_companies,
    suggest_jobs,
    view_batch,
)
from backend.jobs.freehire import find_links
from backend.jobs.links import (
    LinksError,
    ListedLink,
    hide_link,
    list_links,
    load_links,
    record_applied,
    show_hidden_links,
)
from backend.jobs.search import (
    Company,
    CompanyMatch,
    HiddenCompany,
    JobsError,
    ListedJob,
    add_companies,
    all_companies,
    find_jobs,
    hidden_keys,
    hide_company,
    hide_job,
    list_found,
    list_hidden_companies,
    load_search,
    look_up_companies,
    show_company,
    show_hidden,
)
from backend.llm.client import LLMError
from backend.nightly.report import (
    Report,
    ReportName,
    list_reports,
    load_report,
    report_to_excel,
)
from backend.nightly.run import (
    is_running,
    is_updating_companies,
    run_now,
    start_clock,
    update_companies_now,
)
from backend.nightly.settings import (
    CompanyUpdate,
    NightlyError,
    Schedule,
    load_settings,
    set_schedule,
)
from backend.nightly.windows import start_with_windows, starts_with_windows
from backend.profile.build import (
    PROFILE_PATH,
    ProfileError,
    load_markdown,
    load_profile,
    save_profile,
    update_from_pdf,
)
from backend.profile.experience import months_worked
from backend.profile.extract import ExtractionError
from backend.profile.roles import (
    merge_roles,
    rate_roles,
    suggest_roles,
)
from backend.profile.schema import Details, Personal, Profile, Role, Search

FRONTEND = Path(__file__).parents[2] / "frontend" / "dist"
LOCAL_HOSTS = ["127.0.0.1", "localhost"]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@asynccontextmanager
async def _work_in_background(app: FastAPI) -> AsyncIterator[None]:
    start_workers()
    start_clock()
    yield


app = FastAPI(title="NextLeap", lifespan=_work_in_background)


class ProfileView(Profile):
    """A profile with facts worked out from it, which are not saved."""

    @computed_field
    def experience_months(self) -> int | None:
        return months_worked(self.resume.experience, date.today())


class ResumeResult(BaseModel):
    profile: ProfileView
    warnings: list[str]


class ProfileUpdate(BaseModel):
    """The parts of a profile the user edits. The resume sections are not here."""

    personal: Personal
    details: Details
    search: Search


class RoleTitle(BaseModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class JobLink(BaseModel):
    link: str
    # Set when the user chose to apply to a company again early.
    anyway: bool = False


class FormAnswers(BaseModel):
    site: SiteName = "greenhouse"
    company: str
    job_id: str
    # By question id.
    answers: dict[str, list[str]]
    anyway: bool = False


class StatusChange(BaseModel):
    status: Literal["applied", "not_submitted"]


class ReplyChange(BaseModel):
    reply: Reply


class ApplicationsView(Applications):
    # Empty until there are enough applications to compare.
    replies: list[ReplyGroup]


class JobsView(BaseModel):
    """The last search, without the jobs the user is done with."""

    searched_at: datetime | None
    # The profile changed after the search, so its rules may be out of date.
    outdated: bool
    companies: int
    unreachable: list[str]
    hidden: int
    jobs: list[ListedJob]
    # The user applies for these on the job site.
    links: list[ListedLink]
    hidden_companies: list[HiddenCompany]
    # Why the last search for links or look at the alerts failed, or empty.
    links_problem: str
    # The preferred locations, the main one first.
    places: list[str]
    # The ones already in the batch, as "company/id".
    batched: list[str]
    # The best ones for the next batch.
    suggested: list[str]


class CompanyName(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]


class JobKey(BaseModel):
    company: str
    id: str


class Reviewing(BaseModel):
    reviewing: bool


class NightlyView(BaseModel):
    schedule: Schedule
    next_run: datetime | None
    running: bool
    starts_with_windows: bool
    reports: list[ReportName]
    company_update: CompanyUpdate | None
    updating_companies: bool


class StartWithWindows(BaseModel):
    wanted: bool


class CompanyNames(BaseModel):
    names: Annotated[list[str], Field(max_length=100)]


@app.middleware("http")
async def reject_other_websites(request: Request, call_next):
    """Stop other sites open in the browser from changing the profile."""
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).hostname not in LOCAL_HOSTS:
        return JSONResponse({"detail": "Requests must come from NextLeap."}, 403)
    return await call_next(request)


# Stops a site from posing as this server by pointing its own address here.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)


def _add_error_handler(error: type[Exception], status: int) -> None:
    @app.exception_handler(error)
    def handle(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status)


_add_error_handler(LinksError, 422)
_add_error_handler(ApplicationsError, 500)
_add_error_handler(ApplyError, 422)
_add_error_handler(BatchError, 422)
_add_error_handler(ExtractionError, 422)
_add_error_handler(JobsError, 422)
_add_error_handler(LLMError, 502)
_add_error_handler(NightlyError, 422)
_add_error_handler(ProfileError, 500)


@app.exception_handler(RepeatError)
def explain_repeat(request: Request, exc: RepeatError) -> JSONResponse:
    return JSONResponse({"detail": str(exc), "can_continue": exc.can_continue}, 409)


@app.get("/api/profile")
def get_profile() -> ProfileView | None:
    profile = load_profile(PROFILE_PATH)
    return profile and _view(profile)


@app.post("/api/resume")
def upload_resume(file: Annotated[UploadFile, File()]) -> ResumeResult:
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The file is larger than 5 MB.")
    with TemporaryDirectory() as folder:
        # A fixed name, because the uploaded one can't be trusted as a path.
        pdf = Path(folder) / "resume.pdf"
        pdf.write_bytes(content)
        profile, warnings = update_from_pdf(pdf, file.filename)
    return ResumeResult(profile=_view(profile), warnings=warnings)


@app.put("/api/profile")
def update_profile(update: ProfileUpdate) -> ProfileView:
    profile = _saved_profile()
    profile.personal = update.personal
    profile.details = update.details
    profile.search = update.search
    return _save(profile)


@app.post("/api/roles/suggest")
def suggest_profile_roles() -> ProfileView:
    profile = _saved_profile()
    markdown = load_markdown()
    suggested = suggest_roles(markdown)
    search = merge_roles(profile.search, suggested, profile.resume_updated_at)
    search.roles = rate_roles(markdown, search.roles)
    profile.search = search
    return _save(profile)


@app.post("/api/roles/rate")
def rate_role(request: RoleTitle) -> Role:
    """Rate a role the user is adding. It is saved with the rest of the profile."""
    _saved_profile()
    return rate_roles(load_markdown(), [Role(title=request.title, added_by="you")])[0]


@app.post("/api/applications/read")
def read_application(request: JobLink) -> PreparedForm:
    """Read a job's form and suggest an answer to each question."""
    profile = _saved_profile()
    return prepare_form(*find_job(request.link), profile, request.anyway)


@app.post("/api/applications/fill")
def fill_application(request: FormAnswers) -> Result:
    """Save the answers, then open the filled form for the user to submit."""
    return open_form(
        request.site,
        request.company,
        request.job_id,
        _saved_profile(),
        request.answers,
        request.anyway,
    )


@app.get("/api/applications")
def get_applications() -> ApplicationsView:
    saved, profile = load_applications(), load_profile(PROFILE_PATH)
    roles = profile.search.roles if profile else []
    return ApplicationsView(
        **dict(saved), replies=compare_replies(saved.applications, roles)
    )


@app.put("/api/applications/limits")
def update_limits(limits: Limits) -> ApplicationsView:
    set_limits(limits)
    return get_applications()


@app.put("/api/applications/{company}/{job_id}")
def update_application(
    company: str, job_id: str, change: StatusChange
) -> ApplicationsView:
    set_status(company, job_id, change.status)
    return get_applications()


@app.put("/api/applications/{company}/{job_id}/reply")
def update_reply(company: str, job_id: str, change: ReplyChange) -> ApplicationsView:
    set_reply(company, job_id, change.reply)
    return get_applications()


@app.get("/api/profile/autointernship")
def download_for_autointernship() -> Response:
    """Download the profile for the browser extension that fills in other sites."""
    return JSONResponse(
        to_autointernship(_saved_profile()),
        headers={"Content-Disposition": 'attachment; filename="autointernship.json"'},
    )


@app.get("/api/profile/details")
def get_details() -> list[DetailGroup]:
    """Return the user's details, to copy into forms on other sites."""
    return list_details(_saved_profile(), load_answers(ANSWERS_PATH))


@app.get("/api/applications/excel")
def download_applications() -> Response:
    return _excel(to_excel(load_applications().applications), "applications.xlsx")


@app.get("/api/batch")
def get_batch() -> BatchView:
    return view_batch(_saved_profile().updated_at)


@app.post("/api/batch")
def add_to_batch(keys: Annotated[list[JobKey], Field(max_length=50)]) -> BatchView:
    """Prepare the forms of jobs from the last search."""
    found = {(job.company, job.id): job for job in load_search().jobs}
    chosen = [found.get((key.company, key.id)) for key in keys]
    jobs = [job for job in chosen if job]
    if len(jobs) < len(keys):
        raise BatchError("Some jobs aren't in your list anymore. Reload the page.")
    add_jobs(jobs)
    return get_batch()


@app.delete("/api/batch")
def clear_batch() -> BatchView:
    with change_batch() as batch:
        batch.items = []
        batch.reviewing = False
    return get_batch()


@app.put("/api/batch/answers")
def answer_batch(answers: list[SharedAnswer]) -> BatchView:
    give_answers(answers)
    return get_batch()


@app.put("/api/batch/again")
def prepare_batch_again() -> BatchView:
    prepare_again(_saved_profile().updated_at)
    return get_batch()


@app.put("/api/batch/reviewing")
def review_batch(change: Reviewing) -> BatchView:
    """Start or stop opening the ready forms one after another."""
    with change_batch() as batch:
        batch.reviewing = change.reviewing
    return get_batch()


@app.put("/api/batch/{company}/{job_id}/{action}")
def change_batch_job(
    company: str, job_id: str, action: Literal["again", "open", "skip", "unskip"]
) -> BatchView:
    with change_batch() as batch:
        item = batch.find(company, job_id)
        if item.stage in ("preparing", "opening"):
            raise BatchError("NextLeap is working on this job. Wait a moment.")
        match action:
            case "again":
                item.stage, item.reason, item.opened = "waiting", "", False
            case "open":
                if item.stage != "prepared":
                    raise BatchError("This form isn't prepared yet.")
                item.wanted = True
            case "skip" | "unskip":
                item.skipped = action == "skip"
    return get_batch()


@app.delete("/api/batch/{company}/{job_id}")
def remove_from_batch(company: str, job_id: str) -> BatchView:
    with change_batch() as batch:
        batch.items.remove(batch.find(company, job_id))
    return get_batch()


@app.get("/api/jobs")
def get_jobs() -> JobsView:
    profile = _saved_profile()
    search, batch, links = load_search(), load_batch(), load_links()
    applications = load_applications()
    jobs = list_found(search, applications, profile)
    return JobsView(
        searched_at=search.searched_at,
        outdated=bool(search.searched_at and search.searched_at < profile.updated_at),
        companies=len(all_companies(search)),
        unreachable=search.unreachable,
        hidden=len(search.hidden) + len(links.hidden),
        jobs=jobs,
        links=list_links(links, search, applications, profile),
        hidden_companies=list_hidden_companies(search, profile),
        links_problem=" ".join(filter(None, [links.problem, links.alerts_problem])),
        places=profile.details.preferred_locations,
        batched=[f"{item.job.company}/{item.job.id}" for item in batch.items],
        suggested=[
            f"{job.company}/{job.id}" for job in suggest_jobs(jobs, batch, BATCH_SIZE)
        ],
    )


@app.post("/api/jobs/find")
def search_jobs() -> JobsView:
    profile = _saved_profile()
    find_jobs(profile)
    find_links(profile)
    find_alert_jobs()
    remove_companies(hidden_keys(load_search(), profile))
    return get_jobs()


@app.delete("/api/jobs/hidden")
def show_hidden_jobs() -> JobsView:
    show_hidden()
    show_hidden_links()
    return get_jobs()


@app.put("/api/jobs/hidden/{company}/{job_id}")
def hide_found_job(company: str, job_id: str) -> JobsView:
    hide_job(company, job_id)
    return get_jobs()


@app.put("/api/jobs/links/{id}/{action}")
def change_link(id: str, action: Literal["hide", "applied"]) -> JobsView:
    if action == "hide":
        hide_link(id)
    else:
        record_applied(id)
    return get_jobs()


@app.put("/api/companies/{action}")
def change_company(action: Literal["hide", "show"], company: CompanyName) -> JobsView:
    """Hide all jobs of a company, or show them again."""
    profile = _saved_profile()
    if action == "hide":
        hide_company(company.name)
        remove_companies(hidden_keys(load_search(), profile))
    else:
        show_company(company.name, profile)
    return get_jobs()


@app.post("/api/companies/look-up")
def find_companies(request: CompanyNames) -> list[CompanyMatch]:
    return look_up_companies(request.names, _saved_profile())


@app.post("/api/companies")
def add_new_companies(companies: list[Company]) -> JobsView:
    add_companies(companies)
    return get_jobs()


@app.get("/api/nightly")
def get_nightly() -> NightlyView:
    settings = load_settings()
    return NightlyView(
        schedule=settings.schedule,
        next_run=settings.next_time(datetime.now(UTC)),
        running=is_running(),
        starts_with_windows=starts_with_windows(),
        reports=list_reports(),
        company_update=settings.company_update,
        updating_companies=is_updating_companies(),
    )


@app.put("/api/nightly")
def update_schedule(schedule: Schedule) -> NightlyView:
    set_schedule(schedule, datetime.now(UTC))
    return get_nightly()


@app.put("/api/nightly/windows")
def update_start(change: StartWithWindows) -> NightlyView:
    start_with_windows(change.wanted)
    return get_nightly()


@app.post("/api/nightly/run")
def run_nightly() -> NightlyView:
    _saved_profile()
    run_now()
    return get_nightly()


@app.post("/api/nightly/companies")
def look_for_companies() -> NightlyView:
    update_companies_now()
    return get_nightly()


@app.get("/api/reports/{name}")
def get_report(name: str) -> Report:
    return load_report(name)


@app.get("/api/reports/{name}/excel")
def download_report(name: str) -> Response:
    return _excel(report_to_excel(load_report(name)), f"report-{name}.xlsx")


@app.post("/api/stop")
def stop_app(request: Request) -> bool:
    """Stop NextLeap, which has no terminal to stop it in when Windows started it."""
    stop = getattr(request.app.state, "stop", None)
    if stop:
        stop()
    return bool(stop)


def _excel(content: bytes, name: str) -> Response:
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _saved_profile() -> Profile:
    profile = load_profile(PROFILE_PATH)
    if profile is None:
        raise HTTPException(404, "Upload a resume first.")
    return profile


def _save(profile: Profile) -> ProfileView:
    profile.updated_at = datetime.now(UTC)
    save_profile(profile, PROFILE_PATH)
    return _view(profile)


def _view(profile: Profile) -> ProfileView:
    return ProfileView.model_validate(profile.model_dump())


if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
else:

    @app.get("/")
    def frontend_missing() -> str:
        return "Build the UI first: npm --prefix frontend run build"
