"""Ask the AI model for structured data. The only module that knows about Groq."""

import os

import groq
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

MODEL = "openai/gpt-oss-120b"


class LLMError(Exception):
    """The AI gave no usable answer. The message is safe to show to the user."""


def generate_json[T: BaseModel](instructions: str, text: str, schema: type[T]) -> T:
    """Return the model's answer to `instructions` about `text`, shaped as `schema`.

    Every field in `schema` must be required and extra fields forbidden, because
    strict mode rejects anything else.
    """
    load_dotenv()
    if not os.environ.get("GROQ_API_KEY"):
        raise LLMError(
            "No Groq API key found. Copy backend/.env.example to backend/.env "
            "and add your key from https://console.groq.com/keys"
        )
    content = _request(instructions, text, schema)
    try:
        return schema.model_validate_json(content)
    except ValidationError as exc:
        raise LLMError("The AI returned an unusable answer. Try again.") from exc


def _request(instructions: str, text: str, schema: type[BaseModel]) -> str:
    try:
        response = groq.Groq().chat.completions.create(
            model=MODEL,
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
    except groq.APIStatusError as exc:
        raise LLMError(_explain_status(exc.status_code)) from exc

    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise LLMError("The text is too long for the AI to process in one go.")
    return choice.message.content or ""


def _explain_status(status: int) -> str:
    match status:
        case 401 | 403:
            return "Groq rejected the API key. Check GROQ_API_KEY in backend/.env."
        case 413:
            return "The text is too long for Groq's free limit."
        case 429:
            return (
                "Groq's free limit is reached. Wait a minute and try again; "
                "if it still fails, today's limit is used up."
            )
        case _:
            return f"Groq could not process the request (error {status}). Try again."
