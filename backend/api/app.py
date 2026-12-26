"""The web API, which also serves the built frontend."""

from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, computed_field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.applications.excel import to_excel
from backend.applications.repeat import RepeatError, check_company, check_same_job
from backend.applications.store import (
    Applications,
    ApplicationsError,
    Limits,
    load_applications,
    set_limits,
    set_status,
)
from backend.apply.answers import Answer, check_answers, prepare, remember
from backend.apply.filler import Result, Task, open_filled_form
from backend.apply.forms import (
    ApplyError,
    Form,
    Job,
    Question,
    SiteName,
    is_resume,
)
from backend.apply.saved import ANSWERS_PATH, load_answers, save_answers
from backend.apply.sites import SITES, find_job
from backend.jobs.search import (
    Company,
    CompanyMatch,
    JobsError,
    ListedJob,
    add_companies,
    all_companies,
    find_jobs,
    hide_job,
    list_found,
    load_search,
    look_up_companies,
    show_hidden,
)
from backend.llm.client import LLMError
from backend.profile.build import (
    PROFILE_PATH,
    RESUME_PATH,
    ProfileError,
    load_markdown,
    load_profile,
    save_profile,
    update_from_pdf,
)
from backend.profile.experience import months_worked
from backend.profile.extract import ExtractionError
from backend.profile.roles import merge_roles, suggest_roles
from backend.profile.schema import Details, Personal, Profile, Search

FRONTEND = Path(__file__).parents[2] / "frontend" / "dist"
LOCAL_HOSTS = ["127.0.0.1", "localhost"]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

app = FastAPI(title="NextLeap")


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


class JobLink(BaseModel):
    link: str
    # Set when the user chose to apply to a company again early.
    anyway: bool = False


class FormQuestion(Question, Answer):
    """A question on a form with the answer NextLeap suggests."""


class PreparedForm(BaseModel):
    job: Job
    url: str
    questions: list[FormQuestion]
    warning: str


class FormAnswers(BaseModel):
    site: SiteName = "greenhouse"
    company: str
    job_id: str
    # By question id.
    answers: dict[str, list[str]]
    anyway: bool = False


class StatusChange(BaseModel):
    status: Literal["applied", "not_submitted"]


class JobsView(BaseModel):
    """The last search, without the jobs the user is done with."""

    searched_at: datetime | None
    # The profile changed after the search, so its rules may be out of date.
    outdated: bool
    companies: int
    unreachable: list[str]
    hidden: int
    jobs: list[ListedJob]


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


_add_error_handler(ApplicationsError, 500)
_add_error_handler(ApplyError, 422)
_add_error_handler(ExtractionError, 422)
_add_error_handler(JobsError, 422)
_add_error_handler(LLMError, 502)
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
        profile, warnings = update_from_pdf(pdf)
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
    suggested = suggest_roles(load_markdown())
    profile.search = merge_roles(profile.search, suggested, profile.resume_updated_at)
    return _save(profile)


@app.post("/api/applications/read")
def read_application(request: JobLink) -> PreparedForm:
    """Read a job's form and suggest an answer to each question."""
    profile = _saved_profile()
    form = _read_new_form(*find_job(request.link), profile, request.anyway)
    answers, warning = prepare(
        form,
        profile,
        load_markdown(),
        load_answers(ANSWERS_PATH),
        RESUME_PATH.exists(),
    )
    return PreparedForm(
        job=form.job,
        url=_form_url(form.job),
        questions=[
            FormQuestion(**question.model_dump(), **answers[question.id].model_dump())
            for question in form.questions
        ],
        warning=warning,
    )


@app.post("/api/applications/fill")
def fill_application(request: FormAnswers) -> Result:
    """Save the answers, then open the filled form for the user to submit."""
    profile = _saved_profile()
    form = _read_new_form(
        request.site, request.company, request.job_id, profile, request.anyway
    )
    check_answers(form, request.answers)
    _remember(form, profile, request.answers)
    name = "_".join((profile.personal.name or "").split())
    return open_filled_form(
        Task(
            form=form,
            url=_form_url(form.job),
            answers=request.answers
            | {q.id: ["Your resume"] for q in form.questions if is_resume(q)},
            resume=RESUME_PATH,
            resume_name=f"{name}_Resume.pdf" if name else "Resume.pdf",
        )
    )


@app.get("/api/applications")
def get_applications() -> Applications:
    return load_applications()


@app.put("/api/applications/limits")
def update_limits(limits: Limits) -> Applications:
    set_limits(limits)
    return load_applications()


@app.put("/api/applications/{company}/{job_id}")
def update_application(company: str, job_id: str, change: StatusChange) -> Applications:
    set_status(company, job_id, change.status)
    return load_applications()


@app.get("/api/applications/excel")
def download_applications() -> Response:
    return Response(
        to_excel(load_applications().applications),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="applications.xlsx"'},
    )


@app.get("/api/jobs")
def get_jobs() -> JobsView:
    profile = _saved_profile()
    search = load_search()
    return JobsView(
        searched_at=search.searched_at,
        outdated=bool(search.searched_at and search.searched_at < profile.updated_at),
        companies=len(all_companies(search)),
        unreachable=search.unreachable,
        hidden=len(search.hidden),
        jobs=list_found(search, load_applications(), profile),
    )


@app.post("/api/jobs/find")
def search_jobs() -> JobsView:
    find_jobs(_saved_profile())
    return get_jobs()


@app.delete("/api/jobs/hidden")
def show_hidden_jobs() -> JobsView:
    show_hidden()
    return get_jobs()


@app.put("/api/jobs/hidden/{company}/{job_id}")
def hide_found_job(company: str, job_id: str) -> JobsView:
    hide_job(company, job_id)
    return get_jobs()


@app.post("/api/companies/look-up")
def find_companies(request: CompanyNames) -> list[CompanyMatch]:
    return look_up_companies(request.names, _saved_profile())


@app.post("/api/companies")
def add_new_companies(companies: list[Company]) -> JobsView:
    add_companies(companies)
    return get_jobs()


def _read_new_form(
    site: SiteName, company: str, job_id: str, profile: Profile, anyway: bool
) -> Form:
    """Read a form, unless the user applied for this job or company recently."""
    saved = load_applications()
    check_same_job(saved, company, job_id)
    form = SITES[site].read_form(company, job_id)
    if not anyway:
        check_company(
            saved,
            company,
            form.job.company_name,
            form.job.title,
            profile.search.roles,
            date.today(),
        )
    return form


def _form_url(job: Job) -> str:
    return SITES[job.site].form_url(job.company, job.id)


def _remember(form: Form, profile: Profile, answers: dict[str, list[str]]) -> None:
    saved = load_answers(ANSWERS_PATH)
    save_answers(remember(form, profile, answers, saved), ANSWERS_PATH)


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
