"""The structure of data/profile.json."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Yearly pay in lakhs of rupees.
Lakhs = Annotated[float, Field(ge=0, le=10_000)]


class _FromResume(BaseModel):
    """Base for parts the AI fills in: strict mode needs every field, no extras."""

    model_config = ConfigDict(extra="forbid")


class WorkProject(_FromResume):
    name: str
    highlights: list[str]


class Experience(_FromResume):
    company: str
    title: str | None
    location: str | None
    start: str | None
    end: str | None
    projects: list[WorkProject]
    highlights: list[str]


class PersonalProject(_FromResume):
    name: str
    context: str | None
    date: str | None
    link: str | None
    highlights: list[str]


class SkillGroup(_FromResume):
    group: str | None
    items: list[str]


class Education(_FromResume):
    institution: str
    degree: str | None
    date: str | None
    grade: str | None
    notes: list[str]


class Resume(_FromResume):
    summary: str | None
    location: str | None
    experience: list[Experience]
    projects: list[PersonalProject]
    skills: list[SkillGroup]
    achievements: list[str]
    education: list[Education]


class Personal(BaseModel):
    name: str | None
    email: str | None
    phone: str | None
    links: list[str]


class Details(BaseModel):
    """What a resume doesn't say. Only the user fills these in, never the AI."""

    gender: Literal["Female", "Male", "Non-binary", "Prefer not to say"] | None = None
    notice_period_days: Annotated[int, Field(ge=0, le=365)] | None = None
    current_ctc_lpa: Lakhs | None = None
    expected_ctc_lpa: Lakhs | None = None
    work_authorization: str | None = None
    relocate: bool | None = None
    preferred_locations: list[str] = []


class Profile(BaseModel):
    personal: Personal
    resume: Resume
    details: Details
    updated_at: datetime
