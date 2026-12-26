import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  type Application,
  type Applications,
  EXCEL_URL,
  getApplications,
  type Limits,
  type Reply,
  saveLimits,
  setApplicationStatus,
  setReply,
} from "./api";
import { NumberField } from "./components/fields";
import { showDay } from "./dates";

const STATUS_NAMES: Record<Application["status"], string> = {
  open: "Form open",
  applied: "Applied",
  not_submitted: "Not submitted",
  unsure: "Not sure",
};

const REPLY_NAMES: Record<Reply, string> = {
  none: "No reply yet",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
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
  const applied = jobs.filter((job) => job.status === "applied");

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
                    {applied.length} applied, {jobs.length} in total
                  </h2>
                  <a className="button" href={EXCEL_URL} download>
                    Download Excel
                  </a>
                </div>
                {applied.length > 0 && <p>{countReplies(applied)}</p>}
                <div className="table">
                  <table>
                    <thead>
                      <tr>
                        <th>Company</th>
                        <th>Role</th>
                        <th>Location</th>
                        <th>Date</th>
                        <th>Status</th>
                        <th>Reply</th>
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
                          onReply={(reply) => void run(() => setReply(job, reply))}
                        />
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
          {list.replies.length > 0 && <Replies groups={list.replies} />}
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
  onReply,
}: {
  job: Application;
  onChange: (status: "applied" | "not_submitted") => void;
  onReply: (reply: Reply) => void;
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
      <td>
        {job.status === "applied" && (
          <select
            aria-label={`Reply for ${job.title} at ${job.company_name}`}
            value={job.reply}
            onChange={(event) => onReply(event.target.value as Reply)}
          >
            {Object.entries(REPLY_NAMES).map(([reply, name]) => (
              <option key={reply} value={reply}>
                {name}
              </option>
            ))}
          </select>
        )}
      </td>
    </tr>
  );
}

/** Sum up the replies, such as "1 interview, 2 rejected, 7 no reply yet". */
function countReplies(applied: Application[]): string {
  const count = (reply: Reply) => applied.filter((job) => job.reply === reply).length;
  const [interviews, offers, rejected] = [
    count("interview"),
    count("offer"),
    count("rejected"),
  ];
  return [
    interviews && `${interviews} ${interviews === 1 ? "interview" : "interviews"}`,
    offers && `${offers} ${offers === 1 ? "offer" : "offers"}`,
    rejected && `${rejected} rejected`,
    `${count("none")} no reply yet`,
  ]
    .filter(Boolean)
    .join(", ");
}

function Replies({ groups }: { groups: Applications["replies"] }) {
  return (
    <section>
      <h2>Which jobs get replies</h2>
      <p>An interview still counts here if the company rejected you afterwards.</p>
      {groups.map(({ title, counts }) => (
        <div key={title} className="table">
          <table className="narrow">
            <thead>
              <tr>
                <th>{title}</th>
                <th>Applied</th>
                <th>Interviews</th>
                <th>Rejected</th>
                <th>No reply yet</th>
              </tr>
            </thead>
            <tbody>
              {counts.map((count) => (
                <tr key={count.name}>
                  <td>{count.name}</td>
                  <td>{count.applied}</td>
                  <td>{count.interviews}</td>
                  <td>{count.rejected}</td>
                  <td>{count.no_reply}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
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
