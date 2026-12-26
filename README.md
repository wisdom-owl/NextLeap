# NextLeap

A job application agent, built step by step. So far it can turn a resume PDF into Markdown.

## Setup (Windows PowerShell, Python 3.13)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
```

## Extract a resume

```powershell
.venv\Scripts\python -m backend.profile.extract "C:\path\to\resume.pdf"
```

The result is saved to `data/resume.md`. Use `-o` to choose another file. Everything runs on
your computer, and `data/` is ignored by git.

Scanned and password-protected PDFs are not supported.

## Project structure

```
backend/            Python
  profile/          resume to profile data
  tests/
  requirements.txt
frontend/           React app (added with the first UI page)
data/               your files (created when you run the app, ignored by git)
pyproject.toml      settings for Ruff and pytest
```

Run all Python commands from the project's top folder. Each backend feature gets its own folder
in `backend/`.

## Checks

Run all three before committing:

```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
```

`ruff check --fix .` and `ruff format .` fix most style problems for you.

Coding standards are in `.claude/skills/nextleap-code-standards/SKILL.md`. Claude Code uses them
automatically, or type `/nextleap-code-standards`.
