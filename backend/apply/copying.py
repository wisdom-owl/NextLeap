"""List the user's details to copy into forms that NextLeap can't fill in."""

from pydantic import BaseModel

from backend.apply.answers import may_be_outdated
from backend.apply.facts import collect_facts
from backend.apply.saved import SavedAnswer
from backend.profile.experience import work_done
from backend.profile.schema import Education, Experience, Profile

_CONTACT = {
    "full_name": "Full name",
    "first_name": "First name",
    "last_name": "Last name",
    "email": "Email",
    "phone": "Phone",
    "current_location": "Current location",
    "linkedin": "LinkedIn",
    "github": "GitHub",
    "website": "Website",
}
_COMMON = {
    "expected_ctc": "Expected pay",
    "current_ctc": "Current pay",
    "notice_period": "Notice period",
    "total_experience": "Total experience",
    "willing_to_relocate": "Willing to relocate",
}


class Detail(BaseModel):
    label: str
    text: str
    # What to look out for before using it, or empty.
    note: str = ""


class DetailGroup(BaseModel):
    title: str
    details: list[Detail]


def list_details(profile: Profile, saved: dict[str, SavedAnswer]) -> list[DetailGroup]:
    """Return what is known about the user, in groups. Unknown details are left out.

    Answers about one company or country are left out, as they would be wrong elsewhere.
    """
    facts = {name: fact.text for name, fact in collect_facts(profile).items()}
    resume = profile.resume
    skills = ", ".join(item for group in resume.skills for item in group.items)
    groups = [
        _group("Contact", {_CONTACT[name]: facts.get(name) for name in _CONTACT}),
        _group(
            "Common questions", {_COMMON[name]: facts.get(name) for name in _COMMON}
        ),
        *map(_job, resume.experience),
        *map(_school, resume.education),
        _group("Skills", {"Skills": skills}),
        DetailGroup(
            title="Your saved answers",
            details=[
                _answer(item, profile)
                for item in saved.values()
                if item.used_for == "any"
            ],
        ),
    ]
    return [group for group in groups if group.details]


def _group(title: str, texts: dict[str, str | None]) -> DetailGroup:
    details = [Detail(label=label, text=text) for label, text in texts.items() if text]
    return DetailGroup(title=title, details=details)


def _job(job: Experience) -> DetailGroup:
    return _group(
        f"{job.title} at {job.company}" if job.title else job.company,
        {
            "Company": job.company,
            "Job title": job.title,
            "Location": job.location,
            "Start": job.start,
            "End": job.end,
            "What you did": "\n".join(work_done(job)),
        },
    )


def _school(school: Education) -> DetailGroup:
    return _group(
        school.institution,
        {
            "College": school.institution,
            "Degree": school.degree,
            "Dates": school.date,
            "Grade": school.grade,
        },
    )


def _answer(item: SavedAnswer, profile: Profile) -> Detail:
    outdated = may_be_outdated(item.question, item, profile)
    return Detail(
        label=item.question,
        text=", ".join(item.values),
        note="Saved before you last changed your profile." if outdated else "",
    )
