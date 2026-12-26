"""Write the profile as a backup file of the AutoInternship browser extension.

It fills in forms on sites that NextLeap can't, such as Workday. Its format is in
https://github.com/pqthangv/AutoInternshipClaude, autointernship/shared.js.
"""

import re
from datetime import date

from backend.apply.facts import collect_facts, country_of
from backend.profile.experience import months_worked
from backend.profile.schema import Education, Experience, Profile

_YES_NO = {True: "yes", False: "no", None: ""}


def to_autointernship(profile: Profile) -> dict:
    """Return what the extension can restore. What isn't known stays empty.

    Leaves out the current pay, gender and work permission, which the user answers
    on each form.
    """
    resume, details = profile.resume, profile.details
    facts = {name: fact.text for name, fact in collect_facts(profile).items()}
    months = months_worked(resume.experience, date.today())
    notice = facts.get("notice_period", "")
    pay = facts.get("expected_ctc", "")
    return {
        "firstName": facts.get("first_name", ""),
        "lastName": facts.get("last_name", ""),
        "email": facts.get("email", ""),
        "phone": facts.get("phone", ""),
        **_home(resume.location or ""),
        "linkedin": facts.get("linkedin", ""),
        "github": facts.get("github", ""),
        "website": facts.get("website", ""),
        "work": [_work(job) for job in resume.experience],
        "projects": [
            {
                "name": project.name,
                "link": project.link or "",
                "highlights": "\n".join(project.highlights),
            }
            for project in resume.projects
        ],
        "education": [_education(school) for school in resume.education],
        "summary": resume.summary or "",
        "skills": ", ".join(item for group in resume.skills for item in group.items),
        "yearsExperience": str(months // 12) if months else "",
        "willingToRelocate": _YES_NO[details.relocate],
        "salary": pay,
        "startDate": "Immediately" if details.notice_period_days == 0 else notice,
        # The extension knows the question about salary, but not this wording.
        "savedAnswers": [{"match": "expected ctc", "answer": pay}] if pay else [],
    }


def _home(location: str) -> dict[str, str]:
    """Split a place such as "Pune, Maharashtra, India"."""
    country = country_of(location)
    parts = [part.strip() for part in location.split(",") if part.strip()]
    if country != "India":
        country = parts[-1] if len(parts) > 1 else ""
    if parts and parts[-1].casefold() == country.casefold():
        parts.pop()
    return {
        "city": parts[0] if parts else "",
        "state": parts[1] if len(parts) == 2 else "",
        "country": country,
    }


def _work(job: Experience) -> dict[str, str]:
    highlights = [
        *job.highlights,
        *(line for project in job.projects for line in project.highlights),
    ]
    return {
        "title": job.title or "",
        "company": job.company,
        "location": job.location or "",
        "start": job.start or "",
        "end": job.end or "",
        "highlights": "\n".join(highlights),
    }


def _education(school: Education) -> dict[str, str]:
    # "B.Tech in Computer Science"
    degree, _, field = (school.degree or "").partition(" in ")
    dates = re.split(r"\s*[-–—]\s+|\s+to\s+|(?<=\d{4})[-–—]", school.date or "")
    grade = school.grade or ""
    return {
        "school": school.institution,
        "degree": degree.strip(),
        "field": field.strip(),
        "start": dates[0] if len(dates) == 2 else "",
        "end": dates[-1],
        # A percentage would be wrong in a box for grade points.
        "gpa": "" if "%" in grade else grade,
    }
