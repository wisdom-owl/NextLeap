import { type FormEvent, useEffect, useState } from "react";
import {
  type FillResult,
  fillApplication,
  type PreparedForm,
  type Question,
  readApplication,
  type RequestError,
  type Status,
} from "./api";
import { TextField } from "./components/fields";
import { Dealbreakers } from "./components/Dealbreakers";
import { QuestionField } from "./components/QuestionField";

type Answers = Record<string, string[]>;

/** `startWith` is a job link to read at once. */
export function ApplyPage({ startWith = "" }: { startWith?: string }) {
  const [link, setLink] = useState(startWith);
  const [form, setForm] = useState<PreparedForm | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [result, setResult] = useState<FillResult | null>(null);
  const [busy, setBusy] = useState<"reading" | "filling" | null>(null);
  const [error, setError] = useState("");
  // What to do again if the user wants to apply to a company early.
  const [retry, setRetry] = useState<(() => void) | null>(null);
  const [anyway, setAnyway] = useState(false);

  async function run(
    action: "reading" | "filling",
    task: () => Promise<void>,
    again: () => void,
  ) {
    setBusy(action);
    setError("");
    setRetry(null);
    setResult(null);
    try {
      await task();
    } catch (reason) {
      const { message, canContinue } = reason as RequestError;
      setError(message);
      if (canContinue) setRetry(() => again);
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    if (startWith) read(false);
    // Only once: a new job gets a new page.
  }, []);

  function read(early: boolean) {
    setAnyway(early);
    void run(
      "reading",
      async () => {
        setForm(null);
        const prepared = await readApplication(link, early);
        setForm(prepared);
        setAnswers(Object.fromEntries(prepared.questions.map((q) => [q.id, q.values])));
      },
      () => read(true),
    );
  }

  function fill(early: boolean) {
    if (!form) return;
    const asked = form.questions.filter((q) => !isDoneOnForm(q) && q.kind !== "file");
    const filled = Object.fromEntries(asked.map((q) => [q.id, answers[q.id] ?? []]));
    void run(
      "filling",
      async () => setResult(await fillApplication(form.job, filled, early)),
      () => fill(true),
    );
  }

  const missing =
    form?.questions.filter((q) => q.status === "ask" && !answers[q.id]?.length) ?? [];

  return (
    <main className="page">
      <form onSubmit={submit(() => read(false))}>
        <fieldset className="plain" disabled={busy !== null}>
          <section>
            <p>
              Paste a job link from greenhouse.io, jobs.lever.co or jobs.ashbyhq.com, or
              from a company's site if it has gh_jid= in it.
            </p>
            <div className="upload">
              <TextField
                label="Job link"
                value={link}
                onChange={(text) => setLink(text ?? "")}
              />
              <button disabled={!link.trim()}>
                {busy === "reading" ? "Reading the form…" : "Read form"}
              </button>
            </div>
          </section>
        </fieldset>
      </form>
      {error && (
        <div className="notice error" role="alert">
          <p>{error}</p>
          {retry && (
            <button type="button" className="secondary" onClick={retry}>
              Continue anyway
            </button>
          )}
        </div>
      )}
      {form && (
        <form onSubmit={submit(() => fill(anyway))}>
          <fieldset className="plain" disabled={busy !== null}>
            <section>
              <h2>{form.job.title}</h2>
              <p>
                {[form.job.company_name, form.job.location].filter(Boolean).join(", ")}
              </p>
              {form.warning && <p className="notice warning">{form.warning}</p>}
              <Dealbreakers reasons={form.dealbreakers} />
            </section>
            <Group
              title="Needs you"
              text="Only you know these. Your answers are kept for the next form."
              status="ask"
              {...{ form, answers, setAnswers }}
            />
            <Group
              title="Please check"
              text="Likely answers. Change any that are wrong."
              status="check"
              {...{ form, answers, setAnswers }}
            />
            <OnForm
              title="Accept on the form"
              text="These are agreements, so read and accept them yourself in the form's window."
              questions={form.questions.filter(
                (q) => isDoneOnForm(q) && q.kind !== "other",
              )}
            />
            <OnForm
              title="Answer on the form"
              text="NextLeap can't fill these, so answer them yourself in the form's window."
              questions={form.questions.filter((q) => q.kind === "other")}
            />
            {form.job.site === "ashby" && (
              <p className="notice warning">
                This company uses Ashby, whose form sends each answer to Ashby as soon as it
                is filled in, before you press Submit.
              </p>
            )}
            <Group
              title="Optional"
              text="The form doesn't need these."
              status="optional"
              folded
              {...{ form, answers, setAnswers }}
            />
            <Group
              title="Ready"
              text="From your profile and saved answers."
              status="ready"
              folded
              {...{ form, answers, setAnswers }}
            />
          </fieldset>
          {result && <Filled result={result} form={form} answers={answers} />}
          <div className="save-bar">
            <p role="status">
              {busy === "filling"
                ? "Filling the form in a new window. Don't type in it yet."
                : result
                  ? "The form is open in a new Edge window."
                  : missing.length > 0
                    ? `${count(missing.length, "question")} still ${missing.length === 1 ? "needs" : "need"} you.`
                  : "Everything NextLeap can fill is answered."}
            </p>
            <button>{busy === "filling" ? "Filling…" : "Fill form"}</button>
          </div>
        </form>
      )}
    </main>
  );
}

interface GroupProps {
  title: string;
  text: string;
  status: Status;
  folded?: boolean;
  form: PreparedForm;
  answers: Answers;
  setAnswers: (change: (current: Answers) => Answers) => void;
}

function Group({
  title,
  text,
  status,
  folded,
  form,
  answers,
  setAnswers,
}: GroupProps) {
  const questions = form.questions.filter((q) => q.status === status);
  if (questions.length === 0) return null;
  const fields = (
    <div className="fields">
      {questions.map((question) =>
        question.kind === "file" ? (
          <p key={question.id}>
            <strong>{question.label}:</strong>{" "}
            {question.values[0] ?? (question.note || "Attach it on the form.")}
          </p>
        ) : (
          <QuestionField
            key={question.id}
            question={question}
            values={answers[question.id] ?? []}
            onChange={(values) =>
              setAnswers((current) => ({ ...current, [question.id]: values }))
            }
          />
        ),
      )}
    </div>
  );
  const heading = `${title} (${questions.length})`;
  return (
    <section>
      {folded ? (
        <details>
          <summary>{heading}</summary>
          <p>{text}</p>
          {fields}
        </details>
      ) : (
        <>
          <h2>{heading}</h2>
          <p>{text}</p>
          {fields}
        </>
      )}
    </section>
  );
}

function OnForm({
  title,
  text,
  questions,
}: {
  title: string;
  text: string;
  questions: Question[];
}) {
  if (questions.length === 0) return null;
  return (
    <section>
      <h2>
        {title} ({questions.length})
      </h2>
      <p>{text}</p>
      <ul>
        {questions.map((question) => (
          <li key={question.id}>{question.label}</li>
        ))}
      </ul>
    </section>
  );
}

function Filled({
  result,
  form,
  answers,
}: {
  result: FillResult;
  form: PreparedForm;
  answers: Answers;
}) {
  return (
    <section>
      <div className="notice success" role="status">
        <h2>The form is open in a new Edge window</h2>
        <p>
          {count(result.filled, "answer")} filled. Review them there, solve the CAPTCHA if
          there is one, and press Submit.{" "}
          {form.job.site === "ashby"
            ? "Ashby already has your resume and these answers, but the company gets your application only when you submit."
            : "Only your resume file has been uploaded so far; the answers are sent when you submit."}{" "}
          The job is added to your Applications list.
        </p>
      </div>
      {result.problems.length > 0 && (
        <div className="notice warning">
          <h3>Fill these in yourself</h3>
          <ul>
            {result.problems.map((problem) => (
              <li key={problem.question}>
                {problem.question}: {problem.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      <details>
        <summary>If the form doesn't accept your submission</summary>
        <p>
          <a href={form.url} target="_blank" rel="noreferrer">
            Open an empty form in your own browser
          </a>
          {" and copy your answers from here."}
        </p>
        <ul className="roles">
          {form.questions
            .filter((q) => q.kind !== "file" && answers[q.id]?.length)
            .map((q) => (
              <CopyLine key={q.id} label={q.label} text={answers[q.id].join(", ")} />
            ))}
        </ul>
      </details>
    </section>
  );
}

function CopyLine({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <li>
      <div className="role-title">
        <div>
          <strong>{label}</strong>
          <p>{text}</p>
        </div>
        <button
          type="button"
          className="secondary"
          aria-label={`Copy ${label}`}
          onClick={() => {
            void navigator.clipboard.writeText(text).then(() => setCopied(true));
          }}
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </li>
  );
}

function submit(action: () => void) {
  return (event: FormEvent) => {
    event.preventDefault();
    action();
  };
}

function isDoneOnForm(question: Question): boolean {
  return question.status === "form";
}

function count(number: number, noun: string): string {
  return `${number} ${noun}${number === 1 ? "" : "s"}`;
}
