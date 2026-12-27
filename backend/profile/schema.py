"""The structure of data/profile.json."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Yearly pay in lakhs of rupees.
Lakhs = Annotated[float, Field(ge=0, le=10_000)]


class StrictModel(BaseModel):
    """Base for what the AI fills in: strict mode needs every field, no extras."""

    model_config = ConfigDict(extra="forbid")


class WorkProject(StrictModel):
    name: str
    highlights: list[str]


class Experience(StrictModel):
    company: str
    title: str | None
    location: str | None
    start: str | None
    end: str | None
    projects: list[WorkProject]
    highlights: list[str]


class PersonalProject(StrictModel):
    name: str
    context: str | None
    date: str | None
    link: str | None
    highlights: list[str]


class SkillGroup(StrictModel):
    group: str | None
    items: list[str]


class Education(StrictModel):
    institution: str
    degree: str | None
    date: str | None
    grade: str | None
    notes: list[str]


class Resume(StrictModel):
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


class Rating(BaseModel):
    """How much of what a role usually asks for is in the resume."""

    level: Literal["Strong", "Good", "Partial", "Weak"]
    has: list[str]
    missing: list[str]


class Role(BaseModel):
    title: Annotated[str, Field(min_length=1)]
    similar_titles: list[str] = []
    evidence: list[str] = []
    added_by: Literal["resume", "you"]
    # None until the AI has looked at it.
    rating: Rating | None = None


class Search(BaseModel):
    """Which jobs to look for."""

    roles: list[Role] = []
    # Titles the user removed, so they are not suggested again.
    removed: list[str] = []
    # The resume_updated_at of the resume the suggestions came from.
    suggested_from: datetime | None = None


class Profile(BaseModel):
    personal: Personal
    resume: Resume
    details: Details
    search: Search = Search()
    resume_updated_at: datetime | None = None
    # As the user named the file. Companies see it too. Never used as a path.
    resume_name: str | None = None
    updated_at: datetime
