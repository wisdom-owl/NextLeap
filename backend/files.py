"""Keep the app's data files whole, even when several processes use them."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock, Timeout
from pydantic import BaseModel, ValidationError


def write_text(path: Path, text: str) -> None:
    """Write a file, replacing the old one only once the new one is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


@contextmanager
def change_file[T: BaseModel](
    path: Path, model: type[T], error: type[Exception]
) -> Iterator[T]:
    """Load a file and save any changes made to it, one user at a time.

    Starts from an empty `model` if there is no file. Raises `error` with a message
    that is safe to show if the file can't be used.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(path.with_suffix(".lock"), timeout=10):
            saved = _read(path, model, error)
            before = saved.model_copy(deep=True)
            yield saved
            if saved != before:
                write_text(path, saved.model_dump_json(indent=2) + "\n")
    except Timeout as exc:
        raise error(f"{path} is busy. Try again.") from exc


def _read[T: BaseModel](path: Path, model: type[T], error: type[Exception]) -> T:
    try:
        return model.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return model()
    except ValidationError as exc:
        raise error(
            f"{path} is damaged. Fix it, or rename it to start again with an empty one."
        ) from exc
