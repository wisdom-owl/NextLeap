"""The web API, which also serves the built frontend."""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.llm.client import LLMError
from backend.profile.build import (
    PROFILE_PATH,
    ProfileError,
    load_profile,
    save_profile,
    update_from_pdf,
)
from backend.profile.extract import ExtractionError
from backend.profile.schema import Details, Personal, Profile

FRONTEND = Path(__file__).parents[2] / "frontend" / "dist"
LOCAL_HOSTS = ["127.0.0.1", "localhost"]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

app = FastAPI(title="NextLeap")


class ResumeResult(BaseModel):
    profile: Profile
    warnings: list[str]


class ProfileUpdate(BaseModel):
    """The parts of a profile the user edits. The resume sections are not here."""

    personal: Personal
    details: Details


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


_add_error_handler(ExtractionError, 422)
_add_error_handler(LLMError, 502)
_add_error_handler(ProfileError, 500)


@app.get("/api/profile")
def get_profile() -> Profile | None:
    return load_profile(PROFILE_PATH)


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
    return ResumeResult(profile=profile, warnings=warnings)


@app.put("/api/profile")
def update_profile(update: ProfileUpdate) -> Profile:
    profile = load_profile(PROFILE_PATH)
    if profile is None:
        raise HTTPException(404, "Upload a resume first.")
    profile.personal = update.personal
    profile.details = update.details
    profile.updated_at = datetime.now(UTC)
    save_profile(profile, PROFILE_PATH)
    return profile


if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
else:

    @app.get("/")
    def frontend_missing() -> str:
        return "Build the UI first: npm --prefix frontend run build"
