import json
from datetime import UTC, date, datetime

import httpx
import pytest

from backend.apply import ashby, greenhouse, lever
from backend.apply.forms import ApplyError, Posting, TemporaryError
from backend.jobs import collect as module
from backend.jobs import search
from backend.jobs.collect import (
    PROGRESS_PATH,
    CollectError,
    collect_companies,
    is_collecting_due,
)

HOST = "https://raw.githubusercontent.com/list"


class Web:
    """The career-ops list, and each company's job locations or the error it gives."""

    def __init__(self):
        self.files = {"greenhouse": "", "lever": "", "ashby": ""}
        self.host = HOST
        self.status = 200
        self.lists = {}
        self.asked = []

    def add(self, site, board, found, **more):
        row = {"ats": site, "board": board, "name": f"{board} Ltd"} | more
        self.files[site] += json.dumps(row) + "\n"
        self.lists[board] = found

    def get(self, url):
        if url.startswith(self.host):
            return httpx.Response(200, text=self.files[url.split("/")[-2]])
        site = url.rsplit("/", 1)[1]
        files = [
            {"download_url": f"{self.host}/{site}/a.ndjson"},
            {"download_url": f"{self.host}/{site}/README.md"},
            {"download_url": None},
        ]
        return httpx.Response(self.status, json=files)

    def list_jobs(self, company):
        self.asked.append(company)
        found = self.lists[company]
        if isinstance(found, Exception):
            raise found
        return [
            Posting(
                company=company,
                id="1",
                company_name="",
                title="Cook",
                location=place,
                posted=datetime.now(UTC),
            )
            for place in found
        ]


@pytest.fixture(autouse=True)
def web(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    starting = tmp_path / "companies.json"
    starting.write_text('{"greenhouse": {"acorn": "Acorn"}}', encoding="utf-8")
    monkeypatch.setattr(search, "STARTING_COMPANIES", starting)
    web = Web()
    monkeypatch.setattr(module, "get", web.get)
    for site in (greenhouse, lever, ashby):
        monkeypatch.setattr(site, "list_jobs", web.list_jobs)
    return web


def known():
    return {c.id: c.site for c in search.all_companies(search.load_search())}


def test_adds_only_companies_that_hire_in_india(web):
    web.add("greenhouse", "birch", ["Berlin", "Pune, India"], region="us")
    web.add("greenhouse", "ACORN", ["Pune"])
    web.add("ashby", "Cedar", ["Remote - India"])
    web.add("ashby", "fir", ApplyError("No list"))
    web.add("ashby", "gum", KeyError("jobs"))
    web.add("lever", "dogwood", ["Indianapolis, Indiana"])
    web.add("lever", "elm", [])
    web.add("lever", "hazel", ["Pune"], region="eu")
    web.add("lever", "../ivy", ["Pune"])
    assert collect_companies() == 2
    assert known() == {"acorn": "greenhouse", "birch": "greenhouse", "Cedar": "ashby"}
    assert not {"hazel", "ACORN", "../ivy"} & set(web.asked)

    # The next week, the others are checked again, but not the ones already added.
    web.asked.clear()
    web.lists["elm"] = ["Delhi"]
    assert collect_companies() == 1
    assert "elm" in known()
    assert "birch" not in web.asked


def test_goes_on_where_it_stopped(web):
    web.add("greenhouse", "birch", ["Pune"])
    web.add("greenhouse", "cedar", TemporaryError("Down"))
    with pytest.raises(CollectError, match="1 companies could not be reached"):
        collect_companies()
    # Several tries, and nothing is added from half a list.
    assert web.asked.count("cedar") == 3
    assert set(known()) == {"acorn"}

    # As if the computer stopped while writing.
    with PROGRESS_PATH.open("a", encoding="utf-8") as file:
        file.write('{"company": {"si')
    web.asked.clear()
    web.lists["cedar"] = ["Delhi"]
    assert collect_companies() == 2
    assert web.asked == ["cedar"]
    assert not PROGRESS_PATH.exists()


def test_a_few_unreachable_companies_do_not_matter(web):
    for number in range(20):
        web.add("lever", f"oak{number}", ["Pune"])
    web.lists["oak7"] = TemporaryError("Down")
    assert collect_companies() == 19
    assert not PROGRESS_PATH.exists()


def test_explains_a_list_that_cannot_be_used(web):
    with pytest.raises(CollectError, match="empty"):
        collect_companies()
    web.files["lever"] = "<html>"
    with pytest.raises(CollectError, match="can't be read"):
        collect_companies()
    web.status = 403
    with pytest.raises(CollectError, match="error 403"):
        collect_companies()


def test_files_from_elsewhere_are_ignored(web):
    web.add("lever", "birch", ["Pune"])
    web.host = "https://elsewhere.example"
    with pytest.raises(CollectError, match="empty"):
        collect_companies()


@pytest.mark.parametrize(
    ("last", "today", "due"),
    [
        # The list that comes with NextLeap was made on Saturday 26 December 2026.
        (None, date(2026, 12, 27), False),
        (None, date(2026, 12, 28), True),
        (date(2026, 12, 28), date(2026, 12, 28), False),
        (date(2026, 12, 28), date(2027, 1, 3), False),
        (date(2026, 12, 28), date(2027, 1, 4), True),
        # The laptop was off on Monday.
        (date(2026, 12, 28), date(2027, 1, 6), True),
        (date(2027, 1, 6), date(2027, 1, 11), True),
    ],
)
def test_is_due_every_monday(last, today, due):
    assert is_collecting_due(last, today) is due
