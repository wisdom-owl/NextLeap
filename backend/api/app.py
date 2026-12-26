"""The web API, which also serves the built frontend."""

from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, computed_field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.apply.answers import Answer, check_answers, prepare, remember
from backend.apply.filler import Result, Task, open_filled_form
from backend.apply.greenhouse import (
    ApplyError,
    Form,
    Job,
    Question,
    find_job,
    form_url,
    read_form,
)
from backend.apply.saved import ANSWERS_PATH, load_answers, save_answers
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


class FormQuestion(Question, Answer):
    """A question on a form with the answer NextLeap suggests."""


class PreparedForm(BaseModel):
    job: Job
    url: str
    questions: list[FormQuestion]
    warning: str


class FormAnswers(BaseModel):
    company: str
    job_id: str
    # By question id.
    answers: dict[str, list[str]]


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


_add_error_handler(ApplyError, 422)
_add_error_handler(ExtractionError, 422)
_add_error_handler(LLMError, 502)
_add_error_handler(ProfileError, 500)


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
    form = read_form(*find_job(request.link))
    answers, warning = prepare(
        form,
        profile,
        load_markdown(),
        load_answers(ANSWERS_PATH),
        RESUME_PATH.exists(),
    )
    return PreparedForm(
        job=form.job,
        url=form_url(form.job.company, form.job.id),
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
    form = read_form(request.company, request.job_id)
    check_answers(form, request.answers)
    _remember(form, profile, request.answers)
    name = "_".join((profile.personal.name or "").split())
    return open_filled_form(
        Task(
            form=form,
            url=form_url(form.job.company, form.job.id),
            answers=request.answers | {"resume": ["Your resume"]},
            resume=RESUME_PATH,
            resume_name=f"{name}_Resume.pdf" if name else "Resume.pdf",
        )
    )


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
