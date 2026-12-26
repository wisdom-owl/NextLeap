"""Take one application from its form to an open window, for the user to submit."""

from datetime import date

from pydantic import BaseModel

from backend.applications.repeat import check_company, check_same_job
from backend.applications.store import load_applications
from backend.apply.answers import Answer, check_answers, prepare, remember
from backend.apply.dealbreakers import find_dealbreakers
from backend.apply.filler import Result, Task, open_filled_form
from backend.apply.forms import ApplyError, Form, Job, Question, SiteName, is_resume
from backend.apply.saved import ANSWERS_PATH, load_answers, save_answers
from backend.apply.sites import SITES
from backend.profile.build import RESUME_PATH, load_markdown
from backend.profile.schema import Profile


class FormChangedError(ApplyError):
    """The questions are not the ones that were answered."""


class FormQuestion(Question, Answer):
    """A question on a form with the answer NextLeap suggests."""


class PreparedForm(BaseModel):
    job: Job
    url: str
    questions: list[FormQuestion]
    warning: str
    # What may rule the user out. It never stops them from applying.
    dealbreakers: list[str] = []

    def as_form(self) -> Form:
        questions = [
            Question(**q.model_dump(include=set(Question.model_fields)))
            for q in self.questions
        ]
        return Form(job=self.job, questions=questions)


def prepare_form(
    site: SiteName,
    company: str,
    job_id: str,
    profile: Profile,
    anyway: bool = False,
    patient: bool = False,
) -> PreparedForm:
    """Read a job's form and suggest an answer to each question.

    `anyway` allows a company the user applied to recently. `patient` raises
    LLMLimitError if the AI can help after a short wait, instead of going on without.
    """
    form = _read_new_form(site, company, job_id, profile, anyway)
    answers, warning = prepare(
        form,
        profile,
        load_markdown(),
        load_answers(ANSWERS_PATH),
        RESUME_PATH.exists(),
        patient,
    )
    return PreparedForm(
        job=form.job,
        url=_form_url(form.job),
        questions=[
            FormQuestion(**question.model_dump(), **answers[question.id].model_dump())
            for question in form.questions
        ],
        warning=warning,
        dealbreakers=find_dealbreakers(form, profile, answers),
    )


def open_form(
    site: SiteName,
    company: str,
    job_id: str,
    profile: Profile,
    answers: dict[str, list[str]],
    anyway: bool = False,
    prepared: PreparedForm | None = None,
) -> Result:
    """Save the answers, then open the filled form for the user to submit.

    Raises FormChangedError if the form isn't the `prepared` one anymore.
    """
    form = _read_new_form(site, company, job_id, profile, anyway)
    if prepared and form.questions != prepared.as_form().questions:
        raise FormChangedError("The company changed this form.")
    check_answers(form, answers)
    saved = load_answers(ANSWERS_PATH)
    save_answers(remember(form, profile, answers, saved), ANSWERS_PATH)
    name = "_".join((profile.personal.name or "").split())
    return open_filled_form(
        Task(
            form=form,
            url=_form_url(form.job),
            answers=answers
            | {q.id: ["Your resume"] for q in form.questions if is_resume(q)},
            resume=RESUME_PATH,
            resume_name=f"{name}_Resume.pdf" if name else "Resume.pdf",
        )
    )


def _read_new_form(
    site: SiteName, company: str, job_id: str, profile: Profile, anyway: bool
) -> Form:
    """Read a form, unless the user applied for this job or company recently."""
    saved = load_applications()
    check_same_job(saved, company, job_id)
    form = SITES[site].read_form(company, job_id)
    if not anyway:
        check_company(
            saved,
            company,
            form.job.company_name,
            form.job.title,
            profile.search.roles,
            date.today(),
        )
    return form


def _form_url(job: Job) -> str:
    return SITES[job.site].form_url(job.company, job.id)
