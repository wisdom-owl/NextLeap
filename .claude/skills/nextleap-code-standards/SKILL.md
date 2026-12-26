---
name: nextleap-code-standards
description: Coding standards for the NextLeap job application agent, covering structure, reuse, Python style, errors, tests and privacy. Use whenever writing, changing, refactoring or reviewing any code in this repository, including small fixes, new modules and tests, and when the user asks whether code is clean, reusable, maintainable or follows standards.
---

# NextLeap code standards

NextLeap grows one small task at a time, so each piece must be easy to reuse and change later.
It also handles a real person's resume and submits things in their name, so privacy and honest
errors matter more than cleverness.

## Before writing

Search `backend/` for a function that already does the job, and extend it if it nearly fits.
Two versions of the same logic drift apart and get fixed in only one place.

## Structure

- Give each function one job. If describing it needs "and", consider splitting it.
- Keep logic apart from the command line and web code. `extract_pdf()` returns text; `main()`
  handles arguments, files and printing. That is what lets other modules import the logic.
- Put each outside service (AI provider, job site, email) behind its own module, so replacing
  one does not touch the rest.
- Python lives in `backend/`, the UI in `frontend/`. They talk only through the API in
  `backend/api/`, so either side can change without breaking the other.
- Group backend code by feature: `backend/profile/` holds everything about the user's profile.
  The API calls the feature folders; they never import from it. Create a folder when its first
  real file arrives, not as an empty placeholder.
- Prefix helpers used only inside a module with `_`. Everything else is something others may
  rely on.

## Reuse

Share code when a second place needs it, not before. Abstractions built for imagined needs
usually fit the real one badly. For the same reason, leave out options and layers nobody uses.

## Python style

Ruff settles formatting, imports and naming, so don't debate them. Beyond that:

- Add type hints to every function in `backend/`, and use `pathlib` for paths.
- Write a one-line docstring on public functions, and on helpers whose name doesn't say enough.
- Comment on why, not what. "One URL can be the start of another" helps; "loop over URLs" doesn't.
- List every package imported directly in `backend/requirements.txt`, with an exact version.

## Frontend

- `frontend/src/api.ts` is the only file that calls the backend. Its types mirror
  `backend/profile/schema.py` and the application models in `backend/`, so change both together.
- Pages hold state and requests; components in `components/` take values and report changes. Reuse
  the inputs in `components/fields.tsx`, which already handle labels and hints.
- Keep what the user typed when a request fails, and show the backend's message as it is.
- Every control needs a visible label and must work with a keyboard and at phone width.
- Add a library only when plain React and CSS become the harder option.
- Nothing secret belongs here: anyone can read what the browser receives.

## Errors

- Each module raises its own named error (such as `ExtractionError`) with a message the user can
  act on: what went wrong and what to do next.
- Catch only the specific exceptions you expect, and keep the cause with `raise ... from exc`.
- Never hide a failure or fill a gap with a guess. A wrong answer on a job application is worse
  than a question to the user.

## Application forms

- Never add code that presses Submit without the user's explicit decision to allow it.
- Pay, work permission, personal and legal questions are answered only by the user. Extend
  `_ONLY_THE_USER` in `backend/apply/answers.py` when a new wording slips through, with a test.
- An answer the AI had any part in is shown under "Please check", never as ready.
- Don't disguise the browser or work around a CAPTCHA.
- When trying real forms, use a made-up person and block every request that isn't a GET.

## Tests

- Cover each behavior and each error the user can see. Test through public functions so that
  refactoring doesn't break tests.
- For a bug, write the test first and watch it fail. Otherwise it may not test the bug at all.
- Use made-up people and generated files. Tests must not call real services, submit
  applications or send email.

## Privacy

Keep resumes, profile data and API keys out of code, tests, logs, error messages and git.
Personal files belong in `data/` and keys in `backend/.env`; both are git-ignored.

## Before saying it's done

```bash
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m pytest
npm --prefix frontend test
npm --prefix frontend run build
```

When the app's behaviour changed, also run `python -m backend.checks.whole_app`, and
`python -m backend.checks.real_forms` for anything about forms. Add new features to them.

Also run the feature itself once. Report what actually happened, including failures and anything
you skipped. Update the README if how to use the app changed.

## When reviewing

1. Read the code and its tests, then run the checks above.
2. Reproduce suspected bugs before reporting them, or say clearly that you haven't.
3. List findings most serious first: bugs and privacy, then structure and reuse, then style.
   Give the file and line, why it matters, and the fix.
4. Say what is fine and should stay. Don't invent problems to fill the list.
5. If asked only for a review, don't change code until the user agrees.
