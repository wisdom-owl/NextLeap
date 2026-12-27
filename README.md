# NextLeap

A job application agent, built step by step. So far it can turn a resume PDF into a
structured profile, suggest which roles to search for, find jobs that suit you, and fill in
application forms, one or many at a time, for you to review and submit. It can do this every
night and report what happened.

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

Each role shows how well your resume matches it: **Strong**, **Good**, **Partial** or **Weak**. The
AI lists the 8 skills employers usually ask for, without seeing your resume. NextLeap then looks for
them in your resume, and the AI gets a second look for the ones not found by name. The most important
skills count most. You see what was found and what wasn't, but it's only a guide: it can miss
something, can differ by a level from one time to the next, and doesn't change which jobs you see.
A role you add yourself is rated too, and gets similar titles. Adding a role uses 2 AI requests, and
**Suggest roles** 3 or more.

### Find jobs

Open **Jobs** and choose **Find jobs**. NextLeap reads the public job lists of the companies it
knows and shows the jobs that suit you. It can read companies that use Greenhouse, Lever or Ashby
for their applications. A job is shown if:

- the title matches one of your roles on the Profile page, or its similar titles
- it is in one of your preferred locations, or anywhere in your country if you gave none
- it isn't a senior or intern job (senior ones are included once you have 5 years)
- it asks for at most 1 year more experience than you have, or doesn't say

Jobs on other sites are listed at the bottom under **Link only**, by the same rules. They come from
[freehire.me](https://freehire.me), a free service that collects the jobs of the last 7 days from
sites such as Foundit, LinkedIn and Naukri, and from company pages. NextLeap can't fill in these
forms: open the job, apply there, and choose **I applied** to keep track of it. Some may have
closed since. This list covers jobs in India only, and is in `data/link_jobs.json`.

It can also show the jobs that Indeed emails you. Create a second Gmail account only for this,
forward those emails to it with a filter in your main account, and add it to `backend/.env` as
`backend/.env.example` shows. **Find jobs** and the nightly run then read the last 7 days, without
changing any email. Alerts from Naukri, LinkedIn and Cutshort can't be read yet.

Jobs at your current employer, the one your resume marks as "Present", are left out. **Hide
company** does the same for any other company, and also removes its forms from your batch unless you
opened them. Both are listed under **Hidden companies**, where you can show them again. A job link
that you paste under **Apply** always works.

Jobs in the first of your preferred locations come before all others, also in the forms NextLeap
picks for you by day and at night. Within that, the best come first: those that mention most of your
skills, with newer jobs ahead of older ones. Each month since a job was posted counts as one matching
skill less.

**Location** shows only the jobs in one of your preferred locations. **Find a company or job title**
searches all lists on the page, also the jobs left out. **Prepare forms** then prepares only ticked
jobs that you see.

These are fixed rules, without AI. freehire.me gets the job titles and country to search for, and
nothing else about you is sent. The jobs that were left out are
listed below with the reason. **Add companies** takes names or job links, one per line, and looks
in all three systems. Check that each company found is the one you meant. A search takes about
2 minutes. Your results are in `data/jobs.json`.

The starting companies are in `backend/jobs/companies.json`. Most were chosen because they had a
job in India when the list was made, from the
[career-ops employer registry](https://github.com/career-ops-hq/career-ops/tree/main/employers) by
Santiago Fernández de Valderrama, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Companies that started hiring in India
since then are added once a week, see [Every night](#every-night). To do it now, which takes about
15 minutes:

```powershell
.venv\Scripts\python -m backend.jobs.collect
```

### Apply for a job

1. Choose **Apply** next to a job, or open **Apply**, paste a job link and choose **Read form**.
   Links from greenhouse.io, jobs.lever.co and jobs.ashbyhq.com work, and links on a company's
   own site that contain `gh_jid=`.
2. Answer what is under **Needs you**, and look over **Please check**.
3. Choose **Fill form**. A new Edge window opens with the form filled in and your resume attached.
4. Fill in anything NextLeap lists as left for you.
5. Review it, accept the agreements, solve the CAPTCHA if there is one, and press Submit.

NextLeap never presses Submit. Your resume file goes to the company's form as soon as it is
attached, which is how these forms work. On Greenhouse and Lever the rest is sent when you submit.
**Ashby's form sends each answer to Ashby as soon as it is filled in**, whoever types it. The
company gets your application only when you submit.

Your answers are kept in `data/answers.json` for the next form. Answers about one company are used
only for that company, and answers about work permission or location only for jobs in the same
country. To forget an answer, empty it and fill the form again.

If you uploaded your resume before this feature existed, upload it once more so that the file
itself is kept (`data/resume.pdf`).

### Apply for many jobs

1. On **Jobs**, tick the jobs you want and choose **Prepare forms**. The 10 best are ticked for
   you, one per company.
2. Do something else. NextLeap reads the forms and drafts answers in the background, about 3
   seconds per form. Nothing about you is sent to the companies yet.
3. Open **Batch**, answer **Questions for you** and look over **Please check**.
4. Choose **Start reviewing**. The first form opens, filled in. Review it, press Submit and close
   its window; the next one then opens by itself. **Pause** stops after the open form, and
   **Skip** leaves a job for later. To skip a form that is already open, close its window.

**May rule you out** marks a form that asks for something your profile doesn't have: over a year more
experience than you have in total, an office in another city when you won't relocate, or permission
to work when you answered No before. You can still apply, but these forms open last. NextLeap says
nothing when it isn't sure, so fill in **Relocate** and your preferred locations on the Profile page.

Only one form is open at a time. A form that can't be prepared or opened shows the reason, and the
others go on. You can close NextLeap at any time: the batch is kept in `data/batch.json` and
continues when you start the app again, but forms only open after **Start reviewing**.

Fill in **Details** on the Profile page first, such as notice period, pay and work permission. They
answer many questions on every form.

Groq's free plan allows about 100 AI requests a day for each model, and each form needs one. When
the limit of the main model is reached, NextLeap goes on with a smaller one, which gives about 100
more. After that, forms are still prepared, with more questions left for you. Only reading a new
resume always waits for the main model, because the smaller one makes mistakes there.

### Forms on other sites

For the forms of link-only jobs, choose **Copy my details** above that list. It opens a small window
to keep beside the form, with a **Copy** button for each detail: contact, pay, notice period, jobs,
education, skills and your saved answers. Answers about one company or country are left out. Nothing
leaves your computer until you paste it.

NextLeap can't fill in the forms of link-only jobs. The free browser extension
[AutoInternship](https://github.com/pqthangv/AutoInternshipClaude) can for some sites, such as
Workday, Oracle and SmartRecruiters. It is a separate project, and works in Chrome and Edge. To
avoid typing your details again:

1. Save your profile, and choose **Download for AutoInternship** on the Profile page.
2. Install the extension from the link there. On its profile page, choose **Restore from backup**,
   pick the file, and attach your resume. Look over what it shows.
3. On an application page, choose **Fill with AutoInternship**, then check everything and submit.

The file has your contact details, resume, notice period, expected CTC and whether you'd relocate.
Your current CTC, gender and work authorization are left out, so answer those yourself. Delete the
file afterwards. Download it again when your profile changes.

### Every night

Open **Report**, tick **Run every night** and choose a time. NextLeap then:

1. tries failed jobs again if the problem may have passed, such as no internet, on 3 nights at most
2. searches for new jobs, including the link-only ones
3. adds the best ones, one per company, until 10 forms are waiting for you, and prepares them
4. writes a report and shows a Windows notification

On Mondays, or the first run after one, it then looks for new companies in the background. It
downloads the career-ops list, checks about 12,500 public job lists for jobs in India, and adds the
companies that have some to `data/jobs.json`. The next search includes them. The Report page shows
how many were added, or what went wrong. If it is interrupted, the next night continues. **Look for
new companies now** on that page does it on any day, which takes about 15 minutes.

The report says what was applied, what wasn't and why, and what would help: open questions and
empty details. Choose **Run now** to do the same at once. A nightly run never opens a form or
sends anything about you to a company.

NextLeap has to be running at that time. If the laptop is asleep or off, the run happens once
NextLeap is running again, and several missed nights give one run. **Start NextLeap with Windows**
adds a shortcut to your own Startup folder, so that it runs without a terminal. Open
http://127.0.0.1:8000 as usual, and choose **Stop NextLeap** on the Report page to stop it.
Problems are then written to `data/nextleap.log`, without your answers. If you move the project
folder, turn the switch off and on again.

The settings are in `data/nightly.json` and the reports in `data/reports/`.

### Your applications

**Applications** lists every job you opened a form for, and **Download Excel** saves the list as a
spreadsheet. The list itself is `data/applications.json`.

| Status | Meaning |
|---|---|
| Form open | The form's window is still open |
| Applied | The company's confirmation page appeared, or you set it yourself |
| Not submitted | The window was closed without submitting |
| Not sure | NextLeap lost track. Check your email and set the status yourself |

When a company answers, choose **Interview**, **Offer** or **Rejected** under **Reply**. Only you can
do this, as NextLeap doesn't read your email. Once you have applied to 10 jobs, **Which jobs get
replies** compares your roles, and the forms NextLeap filled in with other sites.

NextLeap won't open a form for a job you already applied to. It warns you if you applied to the
same company in the last 60 days for a similar role, or 30 days for a different one. You can
change both numbers on the page. Jobs that are "Not submitted" don't count.

The app can only be opened on this computer.

**Privacy:** the resume text is sent to Groq to be sorted into fields and to suggest roles. Your
name, email, phone number and links are replaced with placeholders first. Your city, employers,
projects and education are sent. When you apply, the form's questions and the wording of questions you
answered before are sent too, but not your saved answers, pay or other details.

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
  alerts/           reads job alert emails
  api/              web API, also serves the built UI
  applications/     the list of jobs applied to, and the rules against repeats
  apply/            reads application forms, answers and fills them
  batch/            prepares many forms, and opens them one by one
  checks/           checks of the running app, started by hand
  jobs/             finds jobs that suit the user
  llm/              talks to the AI model
  nightly/          the nightly run, its report, and starting with Windows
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

Two more checks use the running app, as a made-up person in a temporary folder. They never touch
`data/` and never send an application:

```powershell
.venv\Scripts\python -m backend.checks.whole_app       # resume to report, about 8 minutes
.venv\Scripts\python -m backend.checks.real_forms 3    # 3 real forms per system, 1-2 minutes
```

`whole_app` needs the AI key and reads the real job lists, but fills in practice forms on this
computer. Edge windows open and close by themselves while it runs. `real_forms` picks jobs at
random, or takes job links instead of a number, and blocks everything that would be sent. Add a
system to check only that one: `real_forms 10 lever`.

`ruff check --fix .` and `ruff format .` fix most style problems for you.

Coding standards are in `.claude/skills/nextleap-code-standards/SKILL.md`. Claude Code uses them
automatically, or type `/nextleap-code-standards`.
