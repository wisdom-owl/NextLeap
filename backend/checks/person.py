"""A made-up person to check NextLeap with, so that nobody's real data is used."""

import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pymupdf

from backend.profile.schema import Profile

ROOT = Path(__file__).parents[2]
RESUME = """\
Bengaluru, India | +91 98765 43210 | asha@example.com \
| [LinkedIn](https://www.linkedin.com/in/asha-rao/) | [GitHub](https://github.com/asha)

# **Asha Rao**

## **Experience**

**Acme Labs** | **Software Engineer** Bengaluru, India | Jul 2024 – Present

- Built REST APIs in Python and FastAPI for billing, used by 40 internal teams.
- Moved nightly reports to AWS Lambda, cutting run time by 60%.
- Explained outage causes to the sales team, which cut repeat tickets by 25%.

## **Skills**

Python, FastAPI, React, PostgreSQL, AWS, Docker

## **Education**

**Visvesvaraya National Institute of Technology, Nagpur** B.Tech in Electronics, 2024
"""


def make_profile() -> Profile:
    """Return the profile NextLeap would make from the resume."""
    place = "Bengaluru, India"
    school = "Visvesvaraya National Institute of Technology, Nagpur"
    job = {
        "company": "Acme Labs",
        "title": "Software Engineer",
        "location": place,
        "start": "Jul 2024",
        "end": "Present",
        "projects": [],
        "highlights": [],
    }
    education = {
        "institution": school,
        "degree": "B.Tech in Electronics",
        "date": "2024",
        "grade": None,
        "notes": [],
    }
    return Profile.model_validate(
        {
            "personal": {
                "name": "Asha Rao",
                "email": "asha@example.com",
                "phone": "+91 98765 43210",
                "links": [
                    "https://www.linkedin.com/in/asha-rao/",
                    "https://github.com/asha",
                ],
            },
            "resume": {
                "summary": None,
                "location": place,
                "experience": [job],
                "projects": [],
                "skills": [],
                "achievements": [],
                "education": [education],
            },
            "details": {"notice_period_days": 60, "current_ctc_lpa": 12},
            "updated_at": datetime.now(UTC),
        }
    )


def write_pdf(path: Path) -> None:
    """Write the resume as a PDF with real headings."""
    with pymupdf.open() as document:
        page, y = document.new_page(), 50
        for line in RESUME.splitlines():
            text = re.sub(r"[#*]|\]\([^)]*\)|\[", "", line).strip()
            if not text:
                continue
            heading = line.startswith("#")
            size = 22 if line.startswith("# ") else 15 if heading else 9
            font = "hebo" if heading else "helv"
            page.insert_text((40, y), text, fontsize=size, fontname=font)
            y += 28 if heading else 14
        document.save(path)


@contextmanager
def empty_folder() -> Iterator[Path]:
    """Work in a temporary folder, so the user's own `data/` is never touched."""
    before = Path.cwd()
    # The form window is a process of its own and must find the code from there.
    os.environ["PYTHONPATH"] = str(ROOT)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.chdir(folder)
        try:
            yield Path(folder)
        finally:
            os.chdir(before)
