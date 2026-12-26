import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.apply import ashby, greenhouse, lever
from backend.apply.forms import ApplyError, Posting, TemporaryError
from backend.jobs import collect as module
from backend.jobs import search
from backend.jobs.collect import CollectError, collect, read_boards

PROGRESS = Path("progress.ndjson")


@pytest.fixture(autouse=True)
def lists(monkeypatch, tmp_path):
    """Fake job lists: a company's job locations, or the error it gives."""
    monkeypatch.chdir(tmp_path)
    starting = tmp_path / "companies.json"
    starting.write_text('{"greenhouse": {"acorn": "Acorn"}}', encoding="utf-8")
    for changed in (module, search):
        monkeypatch.setattr(changed, "STARTING_COMPANIES", starting)
    lists = {}

    def list_jobs(company):
        asked.append(company)
        found = lists[company]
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

    asked = lists["asked"] = []
    for site in (greenhouse, lever, ashby):
        monkeypatch.setattr(site, "list_jobs", list_jobs)
    return lists


def write_boards(*rows):
    for site, board, *region in rows:
        path = Path("boards") / site / f"{board[0].lower()}.ndjson"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {"ats": site, "board": board, "name": f"{board} Ltd"}
        row |= {"region": region[0]} if region else {}
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    return read_boards(Path("boards"))


def starting():
    return {c.id: (c.site, c.name) for c in search.starting_companies()}


def test_adds_only_companies_that_hire_in_india(lists):
    lists |= {
        "birch": ["Berlin", "Pune, India"],
        "Cedar": ["Remote - India"],
        "dogwood": ["Indianapolis, Indiana"],
        "elm": [],
        "fir": ApplyError("No list"),
        "gum": KeyError("jobs"),
    }
    companies = write_boards(
        ("greenhouse", "birch", "us"),
        ("ashby", "Cedar"),
        ("lever", "dogwood", "us"),
        ("lever", "elm", "us"),
        ("ashby", "fir"),
        ("ashby", "gum"),
        ("lever", "hazel", "eu"),
        ("greenhouse", "ACORN", "us"),
        ("workday", "ivy"),
    )
    assert collect(companies, PROGRESS) == 0
    assert starting() == {
        "acorn": ("greenhouse", "Acorn"),
        "birch": ("greenhouse", "birch Ltd"),
        "Cedar": ("ashby", "Cedar Ltd"),
    }
    assert not {"hazel", "ACORN", "ivy"} & set(lists["asked"])
    # The next time starts from the beginning.
    assert not PROGRESS.exists()


def test_goes_on_where_it_stopped(lists):
    lists |= {"birch": ["Pune"], "cedar": TemporaryError("Down")}
    companies = write_boards(("greenhouse", "birch"), ("greenhouse", "cedar"))
    assert collect(companies, PROGRESS) == 1
    assert set(starting()) == {"acorn", "birch"}

    lists["asked"].clear()
    lists["cedar"] = ["Delhi"]
    assert collect(companies, PROGRESS) == 0
    assert lists["asked"] == ["cedar"]
    assert set(starting()) == {"acorn", "birch", "cedar"}


def test_explains_wrong_files():
    with pytest.raises(CollectError, match="No company lists found"):
        read_boards(Path("nowhere"))
    PROGRESS.write_text("{", encoding="utf-8")
    with pytest.raises(CollectError, match="damaged"):
        collect([], PROGRESS)
