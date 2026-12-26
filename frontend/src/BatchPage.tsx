import { useCallback, useEffect, useState } from "react";
import {
  answerBatch,
  type Batch,
  type BatchJob,
  changeBatchJob,
  getBatch,
  prepareBatchAgain,
  removeFromBatch,
  setReviewing,
  type SharedQuestion,
} from "./api";
import { Dealbreakers } from "./components/Dealbreakers";
import { QuestionField } from "./components/QuestionField";

const STATUS_NAMES: Record<BatchJob["status"], string> = {
  waiting: "Waiting",
  preparing: "Preparing",
  needs_you: "Needs you",
  ready: "Ready",
  skipped: "Skipped",
  failed: "Couldn't prepare or open",
  opening: "Opening",
  open: "Form open",
  applied: "Applied",
  not_submitted: "Not submitted",
  unsure: "Not sure",
};
const REFRESH_MS = 2000;
const GOOD_BATCH = 10;

type Answers = Record<string, string[]>;
type Run = (request: () => Promise<Batch>) => Promise<boolean>;

/** The batch changes in the background, so it is loaded again every few seconds. */
export function BatchPage({ visible }: { visible: boolean }) {
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState("");
  // What the user typed and hasn't saved, by question.
  const [edits, setEdits] = useState<Answers>({});

  const run: Run = useCallback(async (request) => {
    try {
      setBatch(await request());
      setError("");
      return true;
    } catch (reason) {
      setError((reason as Error).message);
      return false;
    }
  }, []);

  useEffect(() => {
    if (!visible) return;
    void run(getBatch);
    const timer = setInterval(() => void run(getBatch), REFRESH_MS);
    return () => clearInterval(timer);
  }, [visible, run]);

  if (!batch || batch.items.length === 0) {
    return (
      <main className="page">
        {error && <Alert text={error} />}
        {batch && (
          <section>
            <p>
              No forms yet. <a href="#jobs">Choose jobs</a> and NextLeap prepares their
              forms here.
            </p>
          </section>
        )}
      </main>
    );
  }

  const all = [...batch.questions, ...batch.checks];
  const changed = all.filter((shared) => keyOf(shared) in edits);

  async function save(): Promise<boolean> {
    if (changed.length === 0) return true;
    const answers = changed.map((shared) => ({
      places: shared.places,
      values: edits[keyOf(shared)],
    }));
    const saved = await run(() => answerBatch(answers));
    if (saved) setEdits({});
    return saved;
  }

  async function review() {
    if (await save()) await run(() => setReviewing(true));
  }

  const count = (...statuses: BatchJob["status"][]) =>
    batch.items.filter((item) => statuses.includes(item.status)).length;
  const ready = count("ready");
  const busy = count("waiting", "preparing");
  const isFinishing = busy > 0 || count("opening", "open") > 0;
  const shown = { edits, setEdits };

  return (
    <main className="page">
      {error && <Alert text={error} />}
      <section>
        <div className="role-title">
          <h2>
            {ready} ready, {count("needs_you")} {count("needs_you") === 1 ? "needs" : "need"}{" "}
            you, {count("applied")} applied
          </h2>
          {batch.reviewing ? (
            <button type="button" onClick={() => void run(() => setReviewing(false))}>
              Pause
            </button>
          ) : (
            <button type="button" disabled={ready === 0} onClick={() => void review()}>
              Start reviewing
            </button>
          )}
        </div>
        <p role="status">{describe(batch, busy)}</p>
        {!isFinishing && ready > 0 && ready < GOOD_BATCH && (
          <p className="meta">
            For more ready forms, answer the questions below, <a href="#jobs">add jobs</a>,
            or add roles on your <a href="#profile">Profile</a>.
          </p>
        )}
        {batch.outdated && (
          <div className="notice warning">
            <p>
              Your profile changed after some forms were prepared. Your answers here are
              kept.
            </p>
            <Again run={run} label="Use the new profile" />
          </div>
        )}
      </section>
      <Questions
        title="Questions for you"
        text="Only you know these. The same question is asked once for all forms. Details on your Profile, such as pay and work permission, answer many of them on every form."
        list={batch.questions}
        {...shown}
      />
      <Questions
        title="Please check"
        text="Likely answers. Change any that are wrong."
        list={batch.checks}
        {...shown}
      />
      {changed.length > 0 && (
        <div className="save-bar">
          <p role="status">Your answers aren't saved yet.</p>
          <button type="button" onClick={() => void save()}>
            Save answers
          </button>
        </div>
      )}
      <section>
        <div className="role-title">
          <h2>Jobs ({batch.items.length})</h2>
          {count("failed") > 0 && <Again run={run} label="Try failed jobs again" />}
        </div>
        <ul className="roles">
          {batch.items.map((item) => (
            <JobRow key={`${item.job.company}/${item.job.id}`} item={item} run={run} />
          ))}
        </ul>
      </section>
    </main>
  );
}

function Alert({ text }: { text: string }) {
  return (
    <p className="notice error" role="alert">
      {text}
    </p>
  );
}

function Again({ run, label }: { run: Run; label: string }) {
  return (
    <button
      type="button"
      className="secondary"
      onClick={() => void run(prepareBatchAgain)}
    >
      {label}
    </button>
  );
}

function Questions({
  title,
  text,
  list,
  edits,
  setEdits,
}: {
  title: string;
  text: string;
  list: SharedQuestion[];
  edits: Answers;
  setEdits: (change: (current: Answers) => Answers) => void;
}) {
  if (list.length === 0) return null;
  return (
    <section>
      <h2>
        {title} ({list.length})
      </h2>
      <p>{text}</p>
      <div className="fields">
        {list.map((shared) => {
          const { question, companies, values } = shared;
          const note = [question.note, `For ${companies.join(", ")}`]
            .filter(Boolean)
            .join(" · ");
          return (
            <QuestionField
              key={keyOf(shared)}
              question={{ ...question, note }}
              values={edits[keyOf(shared)] ?? values}
              onChange={(changed) =>
                setEdits((current) => ({ ...current, [keyOf(shared)]: changed }))
              }
            />
          );
        })}
      </div>
    </section>
  );
}

function JobRow({ item, run }: { item: BatchJob; run: Run }) {
  const { job, status } = item;
  const name = `${job.title} at ${job.company_name}`;
  const act = (label: string, action: Parameters<typeof changeBatchJob>[1]) => (
    <button
      type="button"
      className="secondary"
      aria-label={`${label}: ${name}`}
      onClick={() => void run(() => changeBatchJob(job, action))}
    >
      {label}
    </button>
  );
  const isClosed = status === "ready" || status === "needs_you" || status === "skipped";
  return (
    <li>
      <div className="role-title">
        <div>
          <h3>
            <a href={item.url} target="_blank" rel="noreferrer">
              {job.title}
            </a>
          </h3>
          <p>
            {job.company_name} · <strong>{STATUS_NAMES[status]}</strong>
          </p>
        </div>
        <div className="actions">
          {(isClosed || status === "not_submitted") && act("Open now", "open")}
          {status === "ready" && act("Skip", "skip")}
          {status === "skipped" && act("Put back", "unskip")}
          {status === "failed" && act("Try again", "again")}
          {(isClosed || ["waiting", "failed", "not_submitted"].includes(status)) && (
            <button
              type="button"
              className="secondary"
              aria-label={`Remove: ${name}`}
              onClick={() => void run(() => removeFromBatch(job))}
            >
              Remove
            </button>
          )}
        </div>
      </div>
      {status === "failed" && <p className="notice warning">{item.reason}</p>}
      {isClosed && item.warning && <p className="meta">{item.warning}</p>}
      {isClosed && <Dealbreakers reasons={item.dealbreakers} />}
      {status === "open" && item.problems.length > 0 && (
        <div className="notice warning">
          <h4>Fill these in yourself</h4>
          <ul>
            {item.problems.map((problem) => (
              <li key={problem.question}>
                {problem.question}: {problem.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

function describe({ items, reviewing, ai_from }: Batch, busy: number): string {
  const open = items.find((item) => item.status === "open");
  if (open) {
    return `The form of ${open.job.company_name} is open. Review it, press Submit and close its window.${reviewing ? " The next one opens by itself." : ""}`;
  }
  if (items.some((item) => item.status === "opening")) {
    return "Filling the next form in a new window. Don't type in it yet.";
  }
  if (ai_from && busy > 0) {
    const time = new Date(ai_from).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    return `${busy} still to prepare. The AI's free limit is reached, so NextLeap continues at ${time}.`;
  }
  if (busy > 0) return `${busy} still to prepare. You can leave this page.`;
  return "Every form is prepared.";
}

/** The first place is enough, as each question of a form is listed once. */
function keyOf({ places: [first] }: SharedQuestion): string {
  return `${first.company}/${first.job_id}/${first.question_id}`;
}
