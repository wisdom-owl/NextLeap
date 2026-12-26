from datetime import UTC, datetime, timedelta

import pytest

from backend.apply.autointernship import to_autointernship
from backend.profile.schema import Details, Education, Personal, Profile

NOW = datetime.now(UTC)


def school(**change):
    values = {
        "institution": "Practice Institute of Technology",
        "degree": "B.Tech in Computer Science",
        "date": "2017 – 2021",
        "grade": "8.4 CGPA",
        "notes": [],
    }
    return Education(**values | change)


@pytest.fixture
def profile(parsed):
    parsed.experience[0].start = (NOW - timedelta(days=880)).strftime("%b %Y")
    parsed.education = [school()]
    return Profile(
        personal=Personal(
            name="Asha Rao",
            email="asha@example.com",
            phone="+91 98765 43210",
            links=["https://www.linkedin.com/in/asha-rao/"],
        ),
        resume=parsed,
        details=Details(
            gender="Female",
            notice_period_days=60,
            current_ctc_lpa=10,
            expected_ctc_lpa=12.5,
            work_authorization="Indian citizen",
            relocate=True,
        ),
        updated_at=NOW,
    )


def test_writes_what_the_extension_can_restore(profile):
    backup = to_autointernship(profile)
    expected = {
        "firstName": "Asha",
        "lastName": "Rao",
        "email": "asha@example.com",
        "phone": "+91 98765 43210",
        "city": "Pune",
        "state": "",
        "country": "India",
        "linkedin": "https://www.linkedin.com/in/asha-rao/",
        "yearsExperience": "2",
        "skills": "Python, C++",
        "salary": "12.5 LPA",
        "startDate": "60 days",
        "willingToRelocate": "yes",
        "savedAnswers": [{"match": "expected ctc", "answer": "12.5 LPA"}],
    }
    assert {key: backup[key] for key in expected} == expected
    [job] = backup["work"]
    assert (job["company"], job["title"], job["end"]) == ("Acme", "Engineer", "Present")
    assert job["highlights"] == "Cut invoice errors by 40%, saving the team's time."
    [education] = backup["education"]
    assert education == {
        "school": "Practice Institute of Technology",
        "degree": "B.Tech",
        "field": "Computer Science",
        "start": "2017",
        "end": "2021",
        "gpa": "8.4 CGPA",
    }


def test_leaves_personal_answers_to_the_user(profile):
    text = str(to_autointernship(profile))
    assert not any(word in text for word in ("Female", "10 LPA", "citizen"))


def test_guesses_nothing(profile):
    profile.details = Details()
    profile.resume.location = None
    profile.resume.education = [school(degree=None, date=None, grade="82%")]
    backup = to_autointernship(profile)
    names = ("city", "country", "salary", "startDate", "willingToRelocate")
    assert [backup[name] for name in names] == [""] * 5
    assert backup["savedAnswers"] == []
    [education] = backup["education"]
    assert (education["degree"], education["end"], education["gpa"]) == ("", "", "")


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Pune, Maharashtra, India", ("Pune", "Maharashtra", "India")),
        ("Bengaluru", ("Bengaluru", "", "India")),
        ("India", ("", "", "India")),
        ("Berlin, Germany", ("Berlin", "", "Germany")),
        ("Berlin", ("Berlin", "", "")),
    ],
)
def test_splits_the_location(profile, location, expected):
    profile.resume.location = location
    backup = to_autointernship(profile)
    assert (backup["city"], backup["state"], backup["country"]) == expected


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        ("2017-2021", ("2017", "2021")),
        ("Aug 2017 - May 2021", ("Aug 2017", "May 2021")),
        ("2021", ("", "2021")),
    ],
)
def test_splits_the_school_dates(profile, dates, expected):
    profile.resume.education = [school(date=dates)]
    [education] = to_autointernship(profile)["education"]
    assert (education["start"], education["end"]) == expected


def test_no_notice_period(profile):
    profile.details.notice_period_days = 0
    assert to_autointernship(profile)["startDate"] == "Immediately"


def test_download(client):
    response = client.get("/api/profile/autointernship")
    assert response.json()["firstName"]
    assert "autointernship.json" in response.headers["content-disposition"]
