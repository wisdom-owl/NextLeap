# NextLeap

A job application agent, built step by step. So far it can turn a resume PDF into a
structured profile, suggest which roles to search for, and fill in job application forms for
you to review and submit.

## Setup (Windows PowerShell, Python 3.13, Node 22.12 or newer, Microsoft Edge)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
npm --prefix frontend install
npm --prefix frontend run build
```

Then add a free Groq API key:

1. Create a key at https://console.groq.com/keys
2. Run `Copy-Item backend/.env.example backend/.env`
3. Open `backend/.env` and paste the key after `GROQ_API_KEY=`

`backend/.env` is ignored by git. Never share or commit your key.

## Run the app

```powershell
.venv\Scripts\python -m backend.api
```

Open http://127.0.0.1:8000 and upload your resume. Press Ctrl+C in the terminal to stop.

Your profile is saved to `data/profile.json` and the resume text to `data/resume.md`. Anything
listed under "Please check" didn't match the resume exactly, so compare it yourself. Uploading a
new resume replaces the contact and resume sections, and keeps your details and roles.

**Suggest roles** finds job titles that fit your resume and shows the lines behind each one. Roles
you add stay, and roles you remove are not suggested again. The suggestions are a starting point,
so check them before searching.

### Apply for a job

1. Open **Apply**, paste a job link and choose **Read form**. Links from greenhouse.io work, and
   links on a company's own site that contain `gh_jid=`.
2. Answer what is under **Needs you**, and look over **Please check**.
3. Choose **Fill form**. A new Edge window opens with the form filled in and your resume attached.
4. Review it, accept the agreements, solve the CAPTCHA if there is one, and press Submit.

NextLeap never presses Submit. Your resume file goes to the company's form as soon as it is
attached, which is how these forms work; the rest is sent when you submit.

Your answers are kept in `data/answers.json` for the next form. Answers about one company are used
only for that company, and answers about work permission or location only for jobs in the same
country. To forget an answer, empty it and fill the form again.

If you uploaded your resume before this feature existed, upload it once more so that the file
itself is kept (`data/resume.pdf`).

The app can only be opened on this computer.

**Privacy:** the resume text is sent to Groq to be sorted into fields and to suggest roles. Your
name, email, phone number and links are replaced with placeholders first. Your city, employers, projects and
education are sent. When you apply, the form's questions and the wording of questions you answered
before are sent too, but not your saved answers, pay or other details.

Scanned and password-protected PDFs are not supported.

### Without the UI

```powershell
.venv\Scripts\python -m backend.profile.build "C:\path\to\resume.pdf"     # build the profile
.venv\Scripts\python -m backend.profile.extract "C:\path\to\resume.pdf"   # only the text, no AI
```

## Work on the UI

After changing anything in `frontend/`, run the build command again. To see changes as you type
instead, keep the backend running, start this in a second terminal and open
http://localhost:5173:

```powershell
npm --prefix frontend run dev
```

## Project structure

```
backend/            Python
  api/              web API, also serves the built UI
  apply/            reads application forms, answers and fills them
  llm/              talks to the AI model
  profile/          resume to profile data
  tests/
  requirements.txt
  .env              your API key (ignored by git)
frontend/           React app
data/               your files (created when you run the app, ignored by git)
pyproject.toml      settings for Ruff and pytest
```

Run all Python commands from the project's top folder. Each backend feature gets its own folder
in `backend/`.

## Checks

Run these before committing:

```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
npm --prefix frontend test
npm --prefix frontend run build
```

`ruff check --fix .` and `ruff format .` fix most style problems for you.

Coding standards are in `.claude/skills/nextleap-code-standards/SKILL.md`. Claude Code uses them
automatically, or type `/nextleap-code-standards`.
