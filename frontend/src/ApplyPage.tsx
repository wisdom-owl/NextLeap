import { type FormEvent, useState } from "react";
import {
  type FillResult,
  fillApplication,
  type PreparedForm,
  type Question,
  readApplication,
  type Status,
} from "./api";
import { TextField } from "./components/fields";
import { QuestionField } from "./components/QuestionField";

type Answers = Record<string, string[]>;

export function ApplyPage() {
  const [link, setLink] = useState("");
  const [form, setForm] = useState<PreparedForm | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [result, setResult] = useState<FillResult | null>(null);
  const [busy, setBusy] = useState<"reading" | "filling" | null>(null);
  const [error, setError] = useState("");

  async function run(action: "reading" | "filling", task: () => Promise<void>) {
    setBusy(action);
    setError("");
    setResult(null);
    try {
      await task();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function read(event: FormEvent) {
    event.preventDefault();
    void run("reading", async () => {
      setForm(null);
      const prepared = await readApplication(link);
      setForm(prepared);
      setAnswers(Object.fromEntries(prepared.questions.map((q) => [q.id, q.values])));
    });
  }

  function fill(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    void run("filling", async () => {
      const asked = form.questions.filter((q) => !isDoneOnForm(q) && q.kind !== "file");
      setResult(
        await fillApplication(
          form.job,
          Object.fromEntries(asked.map((q) => [q.id, answers[q.id] ?? []])),
        ),
      );
    });
  }

  const missing =
    form?.questions.filter((q) => q.status === "ask" && !answers[q.id]?.length) ?? [];

  return (
    <main className="page">
      <form onSubmit={read}>
        <fieldset className="plain" disabled={busy !== null}>
          <section>
            <p>
              Paste a link from greenhouse.io, or from a company's site if it has gh_jid=
              in it.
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
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {form && (
        <form onSubmit={fill}>
          <fieldset className="plain" disabled={busy !== null}>
            <section>
              <h2>{form.job.title}</h2>
              <p>
                {[form.job.company_name, form.job.location].filter(Boolean).join(", ")}
              </p>
              {form.warning && <p className="notice warning">{form.warning}</p>}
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
            <OnForm questions={form.questions.filter(isDoneOnForm)} />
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

function OnForm({ questions }: { questions: Question[] }) {
  if (questions.length === 0) return null;
  return (
    <section>
      <h2>Accept on the form ({questions.length})</h2>
      <p>These are agreements, so read and accept them yourself in the form's window.</p>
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
          there is one, and press Submit. Only your resume file has been uploaded so far;
          the answers are sent when you submit.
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

function isDoneOnForm(question: Question): boolean {
  return question.status === "form";
}

function count(number: number, noun: string): string {
  return `${number} ${noun}${number === 1 ? "" : "s"}`;
}
