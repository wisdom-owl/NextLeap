"""Ask the AI model for structured data. The only module that knows about Groq."""

import os

import groq
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

MODEL = "openai/gpt-oss-120b"
# Groq counts its free limit for each model apart. This one is smaller and less exact.
BACKUP_MODEL = "openai/gpt-oss-20b"
# The limit per minute ends within this many seconds. The one per day takes longer.
_SHORT_WAIT = 90


class LLMError(Exception):
    """The AI gave no usable answer. The message is safe to show to the user."""


class LLMLimitError(LLMError):
    """The free limit is reached. `wait` is in seconds, or None if it is too long."""

    def __init__(self, wait: float | None) -> None:
        when = "in a minute" if wait else "tomorrow, or use fewer AI requests a day"
        super().__init__(f"Groq's free limit is reached. Try again {when}.")
        self.wait = wait


def generate_json[T: BaseModel](
    instructions: str, text: str, schema: type[T], *, backup: bool = True
) -> T:
    """Return the model's answer to `instructions` about `text`, shaped as `schema`.

    Every field in `schema` must be required and extra fields forbidden, because
    strict mode rejects anything else. The backup model answers when the limit of the
    main one is reached, unless `backup` is off.
    """
    load_dotenv()
    if not os.environ.get("GROQ_API_KEY"):
        raise LLMError(
            "No Groq API key found. Copy backend/.env.example to backend/.env "
            "and add your key from https://console.groq.com/keys"
        )
    try:
        content = _request(MODEL, instructions, text, schema)
    except LLMLimitError as main:
        if not backup:
            raise
        try:
            content = _request(BACKUP_MODEL, instructions, text, schema)
        except LLMLimitError as exc:
            waits = [error.wait for error in (main, exc) if error.wait]
            raise LLMLimitError(min(waits, default=None)) from exc
    try:
        return schema.model_validate_json(content)
    except ValidationError as exc:
        raise LLMError("The AI returned an unusable answer. Try again.") from exc


def _request(model: str, instructions: str, text: str, schema: type[BaseModel]) -> str:
    try:
        response = groq.Groq().chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": instructions},
                {"role": "user", "content": text},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
            reasoning_effort="low",
            include_reasoning=False,
            temperature=0,
        )
    except groq.APIConnectionError as exc:
        raise LLMError(
            "Could not reach Groq. Check your internet connection and try again."
        ) from exc
    except groq.RateLimitError as exc:
        wait = _seconds(exc.response.headers.get("retry-after"))
        raise LLMLimitError(wait if wait <= _SHORT_WAIT else None) from exc
    except groq.APIStatusError as exc:
        raise LLMError(_explain_status(exc.status_code)) from exc

    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise LLMError("The text is too long for the AI to process in one go.")
    return choice.message.content or ""


def _seconds(header: str | None) -> float:
    try:
        return float(header or "")
    except ValueError:
        return _SHORT_WAIT


def _explain_status(status: int) -> str:
    match status:
        case 401 | 403:
            return "Groq rejected the API key. Check GROQ_API_KEY in backend/.env."
        case 413:
            return "The text is too long for Groq's free limit."
        case _:
            return f"Groq could not process the request (error {status}). Try again."
