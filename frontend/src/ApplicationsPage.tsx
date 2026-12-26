import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  type Application,
  type Applications,
  EXCEL_URL,
  getApplications,
  type Limits,
  saveLimits,
  setApplicationStatus,
} from "./api";
import { NumberField } from "./components/fields";
import { showDay } from "./dates";

const STATUS_NAMES: Record<Application["status"], string> = {
  open: "Form open",
  applied: "Applied",
  not_submitted: "Not submitted",
  unsure: "Not sure",
};

/** The list is loaded each time the page is shown, as jobs change in other windows. */
export function ApplicationsPage({ visible }: { visible: boolean }) {
  const [list, setList] = useState<Applications | null>(null);
  const [error, setError] = useState("");

  const run = useCallback(async (request: () => Promise<Applications>) => {
    try {
      setList(await request());
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, []);

  useEffect(() => {
    if (!visible) return;
    const load = () => void run(getApplications);
    load();
    window.addEventListener("focus", load);
    return () => window.removeEventListener("focus", load);
  }, [visible, run]);

  const jobs = [...(list?.applications ?? [])].sort(
    (a, b) => Date.parse(b.date) - Date.parse(a.date),
  );
  const applied = jobs.filter((job) => job.status === "applied").length;

  return (
    <main className="page">
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {!list && !error && <p>Loading your applications…</p>}
      {list && (
        <>
          <section>
            {jobs.length === 0 ? (
              <p>
                No jobs yet. <a href="#apply">Fill a form</a> and it will appear here.
              </p>
            ) : (
              <>
                <div className="role-title">
                  <h2>
                    {applied} applied, {jobs.length} in total
                  </h2>
                  <a className="button" href={EXCEL_URL} download>
                    Download Excel
                  </a>
                </div>
                <div className="table">
                  <table>
                    <thead>
                      <tr>
                        <th>Company</th>
                        <th>Role</th>
                        <th>Location</th>
                        <th>Date</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobs.map((job) => (
                        <Row
                          key={`${job.company}/${job.job_id}`}
                          job={job}
                          onChange={(status) =>
                            void run(() => setApplicationStatus(job, status))
                          }
                        />
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
          <LimitsForm
            saved={list.limits}
            onSave={(limits) => run(() => saveLimits(limits))}
          />
        </>
      )}
    </main>
  );
}

function Row({
  job,
  onChange,
}: {
  job: Application;
  onChange: (status: "applied" | "not_submitted") => void;
}) {
  // The user can only choose a clear result. The others are set by NextLeap.
  const isClear = job.status === "applied" || job.status === "not_submitted";
  return (
    <tr>
      <td>{job.company_name}</td>
      <td>
        <a href={job.url} target="_blank" rel="noreferrer">
          {job.title}
        </a>
      </td>
      <td>{job.location}</td>
      <td>{showDay(job.date)}</td>
      <td>
        <select
          aria-label={`Status of ${job.title} at ${job.company_name}`}
          value={job.status}
          onChange={(event) =>
            onChange(event.target.value as "applied" | "not_submitted")
          }
        >
          {!isClear && (
            <option value={job.status} disabled>
              {STATUS_NAMES[job.status]}
            </option>
          )}
          <option value="applied">{STATUS_NAMES.applied}</option>
          <option value="not_submitted">{STATUS_NAMES.not_submitted}</option>
        </select>
      </td>
    </tr>
  );
}

function LimitsForm({
  saved,
  onSave,
}: {
  saved: Limits;
  onSave: (limits: Limits) => void;
}) {
  const [limits, setLimits] = useState(saved);
  const changed =
    limits.same_role_days !== saved.same_role_days ||
    limits.other_role_days !== saved.other_role_days;

  function save(event: FormEvent) {
    event.preventDefault();
    onSave(limits);
  }

  return (
    <form onSubmit={save}>
      <section>
        <h2>Applying again</h2>
        <p>NextLeap warns you if you applied to the same company more recently than this.</p>
        <div className="fields">
          <NumberField
            label="Same or similar role"
            hint="Days to wait"
            max={365}
            value={limits.same_role_days}
            onChange={(days) => setLimits({ ...limits, same_role_days: days ?? 0 })}
          />
          <NumberField
            label="Different role"
            hint="Days to wait"
            max={365}
            value={limits.other_role_days}
            onChange={(days) => setLimits({ ...limits, other_role_days: days ?? 0 })}
          />
        </div>
        <div>
          <button disabled={!changed}>Save</button>
        </div>
      </section>
    </form>
  );
}
