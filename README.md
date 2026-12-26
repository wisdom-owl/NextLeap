# NextLeap

A job application agent, built step by step. So far it can turn a resume PDF into a
structured profile.

## Setup (Windows PowerShell, Python 3.13)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
```

Then add a free Groq API key:

1. Create a key at https://console.groq.com/keys
2. Run `Copy-Item backend/.env.example backend/.env`
3. Open `backend/.env` and paste the key after `GROQ_API_KEY=`

`backend/.env` is ignored by git. Never share or commit your key.

## Build a profile

```powershell
.venv\Scripts\python -m backend.profile.build "C:\path\to\resume.pdf"
```

This saves the resume text to `data/resume.md` and the profile to `data/profile.json`. Anything
listed under "Please check" didn't match the resume exactly, so compare it yourself. Running it
again updates the resume parts and keeps what you entered under `details`.

**Privacy:** the resume text is sent to Groq to be sorted into fields. Your name, email, phone
number and links are replaced with placeholders first. Your city, employers, projects and
education are sent.

Scanned and password-protected PDFs are not supported.

To get only the text, without using the AI:

```powershell
.venv\Scripts\python -m backend.profile.extract "C:\path\to\resume.pdf"
```

## Project structure

```
backend/            Python
  llm/              talks to the AI model
  profile/          resume to profile data
  tests/
  requirements.txt
  .env              your API key (ignored by git)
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
