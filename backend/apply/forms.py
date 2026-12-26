"""What a job and its application form look like, whichever system they are on."""

import html
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# The application systems NextLeap can use.
SiteName = Literal["greenhouse", "lever", "ashby"]

# other: a control NextLeap can't fill, so the user does it on the form.
Kind = Literal[
    *("text", "long_text", "number", "date", "choice", "choices", "search"),
    *("file", "consent", "other"),
]


class ApplyError(Exception):
    """An application form could not be used. The message is safe to show."""


class Job(BaseModel):
    site: SiteName = "greenhouse"
    company: str
    id: str
    company_name: str
    title: str
    location: str


class Posting(BaseModel):
    """An open job in a company's list."""

    site: SiteName = "greenhouse"
    company: str
    id: str
    # Empty if the list doesn't say.
    company_name: str
    title: str
    location: str
    posted: datetime
    # Some lists include it, which saves a request for each job. Never saved.
    description: str = Field("", exclude=True)


class Question(BaseModel):
    # Well-known questions share one id on every system, such as "email".
    id: str
    label: str
    description: str = ""
    required: bool
    kind: Kind
    options: list[str] = []
    # The control's name on the page, where that isn't the id.
    field: str = ""


class Form(BaseModel):
    job: Job
    questions: list[Question]


def is_resume(question: Question) -> bool:
    """Say whether the user's resume belongs in this question."""
    if question.kind != "file":
        return False
    asks_for_it = re.search(r"\b(resume|résumé|cv)\b", question.label, re.IGNORECASE)
    return question.id == "resume" or bool(asks_for_it)


class TemporaryError(ApplyError):
    """A problem that may be gone later, so trying again makes sense."""


def closed_job() -> ApplyError:
    return ApplyError("This job isn't open anymore, or the link is incomplete.")


def unreadable_form() -> ApplyError:
    return ApplyError(
        "NextLeap can't read this form. Apply on the company's site instead."
    )


def plain_text(markup: str) -> str:
    """Return HTML as one line of text."""
    text = re.sub(r"<[^>]+>", " ", html.unescape(markup))
    return " ".join(html.unescape(text).split())


def plain_lines(markup: str) -> str:
    """Return HTML as text, one line per paragraph."""
    parts = re.split(r"</(?:p|li|h\d|div)>|<br\s*/?>", html.unescape(markup))
    return "\n".join(line for part in parts if (line := plain_text(part)))
