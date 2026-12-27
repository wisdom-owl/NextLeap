from types import SimpleNamespace

import groq
import httpx
import pytest
from pydantic import BaseModel

from backend.llm import client
from backend.llm.client import LLMError, LLMLimitError, generate_json

REQUEST = httpx.Request("POST", "https://example.com")


class Answer(BaseModel):
    city: str


@pytest.fixture
def fake_groq(monkeypatch):
    """Replace Groq so that no test can reach the real service."""
    monkeypatch.setattr(client, "load_dotenv", lambda: None)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def _reply(
        content='{"city": "Pune"}', finish_reason="stop", error=None, backup_error=None
    ):
        """Give `backup_error` as False for a backup model that works."""
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            is_backup = kwargs["model"] == client.BACKUP_MODEL
            failed = error if backup_error is None or not is_backup else backup_error
            if failed:
                raise failed
            message = SimpleNamespace(content=content)
            choice = SimpleNamespace(message=message, finish_reason=finish_reason)
            return SimpleNamespace(choices=[choice])

        completions = SimpleNamespace(create=create)
        fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        monkeypatch.setattr(client.groq, "Groq", lambda: fake)
        return calls

    return _reply


def test_returns_validated_answer(fake_groq):
    calls = fake_groq()
    assert generate_json("Find the city.", "I live in Pune.", Answer).city == "Pune"
    assert [m["content"] for m in calls[0]["messages"]] == [
        "Find the city.",
        "I live in Pune.",
    ]
    assert calls[0]["response_format"]["json_schema"]["strict"] is True


def test_missing_key(fake_groq, monkeypatch):
    calls = fake_groq()
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(LLMError, match="No Groq API key"):
        generate_json("", "", Answer)
    assert not calls


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "rejected the API key"),
        (413, "too long"),
        (500, "error 500"),
    ],
)
def test_explains_groq_errors(fake_groq, status, message):
    response = httpx.Response(status, request=REQUEST)
    fake_groq(error=groq.APIStatusError("failed", response=response, body=None))
    with pytest.raises(LLMError, match=message):
        generate_json("", "", Answer)


@pytest.mark.parametrize(
    ("retry_after", "wait"), [("12.5", 12.5), ("5400", None), (None, 90)]
)
def test_tells_a_short_wait_from_a_used_up_day(fake_groq, retry_after, wait):
    headers = {"retry-after": retry_after} if retry_after else {}
    response = httpx.Response(429, request=REQUEST, headers=headers)
    fake_groq(error=groq.RateLimitError("limit", response=response, body=None))
    with pytest.raises(LLMLimitError, match="limit is reached") as error:
        generate_json("", "", Answer)
    assert error.value.wait == wait


def test_no_internet(fake_groq):
    fake_groq(error=groq.APIConnectionError(request=REQUEST))
    with pytest.raises(LLMError, match="internet connection"):
        generate_json("", "", Answer)


@pytest.mark.parametrize("content", ["", "not json", '{"town": "Pune"}', None])
def test_unusable_answer(fake_groq, content):
    fake_groq(content=content)
    with pytest.raises(LLMError, match="unusable answer"):
        generate_json("", "", Answer)


def test_answer_cut_short(fake_groq):
    fake_groq(content='{"city": "Pu', finish_reason="length")
    with pytest.raises(LLMError, match="too long"):
        generate_json("", "", Answer)


def limit(retry_after):
    response = httpx.Response(
        429, request=REQUEST, headers={"retry-after": retry_after}
    )
    return groq.RateLimitError("limit", response=response, body=None)


def test_backup_model_answers_when_the_limit_is_reached(fake_groq):
    calls = fake_groq(error=limit("5400"), backup_error=False)
    assert generate_json("", "", Answer).city == "Pune"
    assert [c["model"] for c in calls] == [client.MODEL, client.BACKUP_MODEL]


def test_backup_model_is_not_used_when_it_is_not_good_enough(fake_groq):
    calls = fake_groq(error=limit("5400"), backup_error=False)
    with pytest.raises(LLMLimitError):
        generate_json("", "", Answer, backup=False)
    assert len(calls) == 1


def test_other_errors_do_not_use_the_backup_model(fake_groq):
    calls = fake_groq(error=groq.APIConnectionError(request=REQUEST))
    with pytest.raises(LLMError):
        generate_json("", "", Answer)
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("main", "backup", "wait"),
    [("5400", "20", 20), ("30", "20", 20), ("30", "5400", 30), ("5400", "5400", None)],
)
def test_waits_for_the_model_that_is_free_first(fake_groq, main, backup, wait):
    fake_groq(error=limit(main), backup_error=limit(backup))
    with pytest.raises(LLMLimitError) as error:
        generate_json("", "", Answer)
    assert error.value.wait == wait
