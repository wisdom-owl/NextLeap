import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  getNightly,
  getReport,
  lookForCompanies,
  type Nightly,
  type Report,
  type ReportLine,
  reportExcelUrl,
  runNightly,
  saveSchedule,
  setStartWithWindows,
  stopNextLeap,
} from "./api";

const REFRESH_MS = 3000;
const GOOD_BATCH = 10;

/** A run goes on in the background, so its state is loaded again every few seconds. */
export function ReportPage({ visible }: { visible: boolean }) {
  const [nightly, setNightly] = useState<Nightly | null>(null);
  const [error, setError] = useState("");
  const [stopped, setStopped] = useState(false);
  // An earlier report the user chose, or empty for the latest.
  const [chosen, setChosen] = useState("");
  const [report, setReport] = useState<Report | null>(null);

  const run = useCallback(async (action: () => Promise<void>) => {
    try {
      await action();
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, []);

  useEffect(() => {
    if (!visible || stopped) return;
    const load = () => void run(async () => setNightly(await getNightly()));
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [visible, stopped, run]);

  const shown = chosen || nightly?.reports[0]?.name || "";
  useEffect(() => {
    if (!shown) return;
    let isCurrent = true;
    void run(async () => {
      const loaded = await getReport(shown);
      if (isCurrent) setReport(loaded);
    });
    return () => {
      isCurrent = false;
    };
  }, [shown, run]);

  async function stop() {
    if (await stopNextLeap()) setStopped(true);
    else throw new Error("Stop NextLeap in the terminal it was started in.");
  }

  if (stopped) {
    return (
      <main className="page">
        <section>
          <p role="status">
            NextLeap is stopped. You can close this page. It won't run at night until you
            start it again.
          </p>
        </section>
      </main>
    );
  }

  return (
    <main className="page">
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {nightly && (
        <>
          <section>
            <div className="role-title">
              <h2>Every night</h2>
              <div className="actions">
                <button
                  type="button"
                  disabled={nightly.running}
                  onClick={() => void run(async () => setNightly(await runNightly()))}
                >
                  {nightly.running ? "Running…" : "Run now"}
                </button>
                <button type="button" className="secondary" onClick={() => void run(stop)}>
                  Stop NextLeap
                </button>
              </div>
            </div>
            <p>
              NextLeap tries failed jobs again, finds new ones and prepares up to{" "}
              {GOOD_BATCH} forms for you. It never opens or submits a form by itself.
            </p>
            <p role="status">{describe(nightly)}</p>
          </section>
          <section>
            <div className="role-title">
              <h2>New companies</h2>
              <button
                type="button"
                className="secondary"
                disabled={nightly.updating_companies}
                onClick={() => void run(async () => setNightly(await lookForCompanies()))}
              >
                {nightly.updating_companies ? "Looking…" : "Look for new companies now"}
              </button>
            </div>
            <p role="status">{describeCompanies(nightly)}</p>
          </section>
          <SettingsForm
            saved={nightly}
            onSave={(schedule, withWindows) =>
              run(async () => {
                setNightly(await saveSchedule(schedule));
                if (withWindows !== nightly.starts_with_windows) {
                  setNightly(await setStartWithWindows(withWindows));
                }
              })
            }
          />
          {nightly.reports.length === 0 && (
            <section>
              <p>No reports yet. The first one appears here after a run.</p>
            </section>
          )}
          {nightly.reports.length > 1 && (
            <div className="field">
              <label htmlFor="report">Show report</label>
              <select
                id="report"
                value={shown}
                onChange={(event) => {
                  const name = event.target.value;
                  // The latest one, so that the next report is shown when it is ready.
                  setChosen(name === nightly.reports[0].name ? "" : name);
                }}
              >
                {nightly.reports.map(({ name, made_at }) => (
                  <option key={name} value={name}>
                    {showTime(made_at)}
                  </option>
                ))}
              </select>
            </div>
          )}
          {report && shown && <ReportView report={report} name={shown} />}
        </>
      )}
    </main>
  );
}

function describeCompanies({
  company_update: update,
  updating_companies,
}: Nightly): string {
  if (updating_companies) {
    return (
      "Looking for companies that hire in India. This takes about 15 minutes. Keep " +
      "NextLeap running; you can use it meanwhile."
    );
  }
  if (!update) {
    return (
      "NextLeap looks for more companies that hire in India on the first nightly run " +
      "from Monday on, or when you choose the button."
    );
  }
  const day = showTime(update.at);
  return update.problem
    ? `Looking for new companies failed on ${day}: ${update.problem} The next nightly run tries again.`
    : `Last looked for new companies on ${day}: ${update.added} added. Find jobs includes them.`;
}

function SettingsForm({
  saved,
  onSave,
}: {
  saved: Nightly;
  onSave: (schedule: Nightly["schedule"], withWindows: boolean) => void;
}) {
  const [enabled, setEnabled] = useState(saved.schedule.enabled);
  const [at, setAt] = useState(saved.schedule.at.slice(0, 5));
  const [withWindows, setWithWindows] = useState(saved.starts_with_windows);
  const changed =
    enabled !== saved.schedule.enabled ||
    at !== saved.schedule.at.slice(0, 5) ||
    withWindows !== saved.starts_with_windows;

  function save(event: FormEvent) {
    event.preventDefault();
    onSave({ enabled, at }, withWindows);
  }

  return (
    <form onSubmit={save}>
      <section>
        <h2>Settings</h2>
        <label className="tick">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
          />
          Run every night
        </label>
        <div className="fields">
          <div className="field">
            <label htmlFor="night-time">Time</label>
            <input
              id="night-time"
              type="time"
              required
              value={at}
              onChange={(event) => setAt(event.target.value)}
            />
            <small>If your laptop is off then, it runs once NextLeap is back.</small>
          </div>
        </div>
        <label className="tick">
          <input
            type="checkbox"
            checked={withWindows}
            onChange={(event) => setWithWindows(event.target.checked)}
          />
          Start NextLeap with Windows
        </label>
        {enabled && !withWindows && (
          <p className="meta">
            Without this, it only runs on days when you start NextLeap yourself.
          </p>
        )}
        <div>
          <button disabled={!changed}>Save</button>
        </div>
      </section>
    </form>
  );
}

function ReportView({ report, name }: { report: Report; name: string }) {
  const waiting = report.ready + report.needs_you;
  const needsYou =
    report.questions.length + report.missing_details.length > 0 || waiting < GOOD_BATCH;
  return (
    <>
      <section>
        <div className="role-title">
          <h2>Report of {showTime(report.made_at)}</h2>
          <a className="button" href={reportExcelUrl(name)} download>
            Download Excel
          </a>
        </div>
        <p>
          {report.since
            ? `What happened since ${showTime(report.since)}.`
            : "What happened so far."}{" "}
          {report.ready} ready, {report.needs_you} waiting for your answers
          {report.still_preparing > 0 && `, ${report.still_preparing} still to prepare`}.{" "}
          <a href="#batch">Open your batch</a>
        </p>
        {report.problems.length > 0 && (
          <div className="notice warning">
            <h3>Something went wrong</h3>
            <ul>
              {report.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </div>
        )}
      </section>
      <Lines title="Applied" lines={report.applied} />
      <Lines title="Not applied" lines={report.not_applied} />
      <Lines
        title="Not sure"
        lines={report.unsure}
        note={
          <>
            Check your email, then set the status under <a href="#applications">Applications</a>.
          </>
        }
      />
      {needsYou && (
        <section>
          <h2>What would help</h2>
          {report.questions.length > 0 && (
            <details>
              <summary>Open questions ({report.questions.length})</summary>
              <p>
                Answer them on <a href="#batch">Batch</a>.
              </p>
              <ul>
                {report.questions.map((question) => (
                  <li key={question}>{question}</li>
                ))}
              </ul>
            </details>
          )}
          {report.missing_details.length > 0 && (
            <p>
              Empty on your <a href="#profile">Profile</a>:{" "}
              {report.missing_details.join(", ")}. Many forms ask for these.
            </p>
          )}
          {waiting < GOOD_BATCH && (
            <p>
              Fewer than {GOOD_BATCH} forms are waiting. For more, add companies on{" "}
              <a href="#jobs">Jobs</a>, or roles and locations on your{" "}
              <a href="#profile">Profile</a>.
            </p>
          )}
        </section>
      )}
      {report.tried_again > 0 && (
        <Lines
          title="Tried again"
          count={report.tried_again}
          lines={report.worked_again}
          note={`${report.worked_again.length} of ${report.tried_again} can be filled in now.`}
        />
      )}
      <Lines
        title="New forms"
        lines={report.prepared}
        note={`${report.jobs_found} new ${report.jobs_found === 1 ? "job suits" : "jobs suit"} you.`}
        always
      />
    </>
  );
}

function Lines({
  title,
  lines,
  note,
  count = lines.length,
  always = false,
}: {
  title: string;
  lines: ReportLine[];
  note?: React.ReactNode;
  count?: number;
  /** Shown even if there are none. */
  always?: boolean;
}) {
  if (count === 0 && !always) return null;
  return (
    <section>
      <h2>
        {title} ({count})
      </h2>
      {note && <p>{note}</p>}
      <ul className="roles">
        {lines.map((line) => (
          <li key={`${line.company}/${line.job_id}`}>
            <h3>
              <a href={line.url} target="_blank" rel="noreferrer">
                {line.title}
              </a>
            </h3>
            <p>
              {line.company_name} · {showTime(line.at)}
            </p>
            {line.why && <p>{line.why}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function describe({ running, next_run }: Nightly): string {
  if (running) return "Running now. You can leave this page.";
  if (next_run) return `Next run: ${showTime(next_run)}`;
  return "Off. Turn it on below, or choose Run now.";
}

function showTime(date: string): string {
  return new Date(date).toLocaleString([], {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
