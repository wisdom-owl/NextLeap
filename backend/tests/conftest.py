import httpx
import pytest

from backend.profile import build
from backend.profile.schema import Resume


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Stop any test from reaching a real job site."""

    def refuse(*args, **kwargs):
        raise httpx.ConnectError("Tests are offline.")

    monkeypatch.setattr(httpx, "request", refuse)


@pytest.fixture
def markdown():
    """A made-up resume, in the form extract_pdf() returns it."""
    return """\
Pune, India | +91 98765 43210 | [asha@example.com](mailto:asha@example.com) \
| [LinkedIn](https://www.linkedin.com/in/asha-rao/)

# **Asha Rao**

## **Experience**

**Acme** | **Engineer** Pune, India | Jul 2021 – Present

### **Billing Platform**

- Cut invoice errors by **40%** , saving the team’s time.

## **Projects**

**Trail Finder**

- | [GitHub](https://github.com/asha/trails)

- Built a hiking map with JavaScript for **2,000 users**.

## **Skills**

**Languages** Python, JavaScript, C++
"""


@pytest.fixture
def parsed():
    """What a correct AI answer for the made-up resume looks like."""
    return Resume.model_validate(
        {
            "summary": None,
            "location": "Pune, India",
            "experience": [
                {
                    "company": "Acme",
                    "title": "Engineer",
                    "location": "Pune, India",
                    "start": "Jul 2021",
                    "end": "Present",
                    "projects": [
                        {
                            "name": "Billing Platform",
                            "highlights": [
                                "Cut invoice errors by 40%, saving the team's time."
                            ],
                        }
                    ],
                    "highlights": [],
                }
            ],
            "projects": [
                {
                    "name": "Trail Finder",
                    "context": None,
                    "date": None,
                    "link": "LINK_2",
                    "highlights": [
                        "Built a hiking map with JavaScript for 2,000 users."
                    ],
                }
            ],
            "skills": [{"group": "Languages", "items": ["Python", "C++"]}],
            "achievements": [],
            "education": [],
        }
    )


@pytest.fixture
def sent(monkeypatch, tmp_path, markdown, parsed):
    """Run in an empty folder with a fake AI, and record the text it is sent."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(build, "extract_pdf", lambda path: markdown)
    texts = []

    def fake_parse(text):
        texts.append(text)
        return parsed

    monkeypatch.setattr(build, "parse_resume", fake_parse)
    return texts
