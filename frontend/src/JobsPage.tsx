import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  addCompanies,
  addToBatch,
  changeCompany,
  changeLink,
  type Company,
  type CompanyMatch,
  findJobs,
  type FoundJob,
  getJobs,
  type HiddenCompany,
  hideJob,
  type Jobs,
  type LinkJob,
  lookUpCompanies,
  showHiddenJobs,
  SITES,
} from "./api";
import { LinesField, SelectField } from "./components/fields";
import { showDay } from "./dates";
import { openDetails } from "./DetailsPage";

const REASONS = {
  experience: "Ask for more experience",
  level: "Senior, lead, manager or intern jobs",
  role: "Other roles",
};

interface Props {
  visible: boolean;
  onApply: (link: string) => void;
  onPrepare: () => void;
}

export function JobsPage({ visible, onApply, onPrepare }: Props) {
  const [found, setFound] = useState<Jobs | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  // The jobs to prepare, once the user has changed the suggested ones.
  const [picked, setPicked] = useState<string[] | null>(null);
  const [place, setPlace] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const run = useCallback(async (request: () => Promise<Jobs>) => {
    try {
      setFound(await request());
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, []);

  useEffect(() => {
    if (visible) void run(getJobs);
  }, [visible, run]);

  async function search() {
    setSearching(true);
    setPicked(null);
    await run(findJobs);
    setSearching(false);
  }

  const suited = found?.jobs.filter((job) => job.left_out === null) ?? [];
  const batched = found?.batched ?? [];
  // A location that was removed on the Profile page can't be chosen anymore.
  const chosenPlace = found?.places.includes(place ?? "") ? place : null;
  const isFiltered = chosenPlace !== null || plain(query) !== "";
  const matches = (job: FoundJob | LinkJob) =>
    (chosenPlace === null || job.places.includes(chosenPlace)) &&
    plain(`${job.company_name} ${job.title}`).includes(plain(query));
  const shown = suited.filter(matches);
  const leftOut = found?.jobs.filter((job) => job.left_out && matches(job)) ?? [];
  const links = found?.links.filter(matches) ?? [];
  const free = shown.filter((job) => !batched.includes(keyOfJob(job)));
  const ticked = picked ?? found?.suggested ?? [];
  // Only what the user sees is prepared. Ticks on other jobs stay for later.
  const chosen = free.filter((job) => ticked.includes(keyOfJob(job)));

  async function prepare() {
    try {
      await addToBatch(chosen);
      const done = chosen.map(keyOfJob);
      const rest = picked?.filter((key) => !done.includes(key)) ?? [];
      setPicked(rest.length > 0 ? rest : null);
      onPrepare();
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <main className="page">
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {found && (
        <>
          <section>
            <div className="role-title">
              <h2>
                {found.searched_at
                  ? `${suited.length} ${suited.length === 1 ? "job suits" : "jobs suit"} you`
                  : "Find jobs that suit you"}
              </h2>
              <button type="button" disabled={searching} onClick={search}>
                {searching ? "Searching…" : "Find jobs"}
              </button>
            </div>
            <p role="status">
              {searching
                ? `Reading the job lists of ${found.companies} companies. This takes about 2 minutes.`
                : describe(found)}
            </p>
            {found.outdated && !searching && (
              <p className="notice warning">
                Your profile changed after this search. Find jobs again to use it.
              </p>
            )}
            {found.unreachable.length > 0 && (
              <details>
                <summary>
                  Couldn't read the jobs of {found.unreachable.length}{" "}
                  {found.unreachable.length === 1 ? "company" : "companies"}
                </summary>
                <p>{found.unreachable.join(", ")}</p>
              </details>
            )}
            {found.links_problem && (
              <p className="notice warning">{found.links_problem}</p>
            )}
            {found.searched_at && (
              <div className="fields">
                <SelectField
                  label="Location"
                  empty="All your locations"
                  options={found.places}
                  value={chosenPlace}
                  onChange={setPlace}
                />
                <div className="field">
                  <label htmlFor="find-job">Find a company or job title</label>
                  <input
                    id="find-job"
                    type="search"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                </div>
              </div>
            )}
            {isFiltered && (
              <p role="status">
                {`Showing ${shown.length} of ${suited.length} jobs that suit you, `}
                {`${links.length} on other sites and ${leftOut.length} left out.`}
                {shown.length + links.length + leftOut.length === 0 &&
                  " If you looked for a company, it has no open job in your locations, " +
                    "or NextLeap doesn't know it yet. Look it up under Add companies."}
              </p>
            )}
            {links.length > 0 && (
              <div>
                {/* Not a link, as the part after # chooses the page. */}
                <button
                  type="button"
                  className="secondary"
                  onClick={() => document.getElementById("links")?.focus()}
                >
                  {links.length} more {links.length === 1 ? "job" : "jobs"} on other sites
                </button>
              </div>
            )}
            {free.length > 0 && (
              <div className="role-title">
                <p>
                  NextLeap can prepare the forms of the ticked jobs while you do something
                  else. Nothing is sent to the companies until you review a form.
                </p>
                <button type="button" disabled={chosen.length === 0} onClick={prepare}>
                  Prepare {chosen.length} {chosen.length === 1 ? "form" : "forms"}
                </button>
              </div>
            )}
            {shown.length > 0 && (
              <ul className="roles">
                {shown.map((job) => (
                  <Suited
                    key={`${job.company}/${job.id}`}
                    job={job}
                    batched={batched.includes(keyOfJob(job))}
                    picked={chosen.includes(job)}
                    onPick={(add) => {
                      const key = keyOfJob(job);
                      setPicked(add ? [...ticked, key] : ticked.filter((k) => k !== key));
                    }}
                    onApply={() => onApply(job.url)}
                    onHide={() => void run(() => hideJob(job))}
                    onHideCompany={() =>
                      void run(() => changeCompany(job.company_name, "hide"))
                    }
                  />
                ))}
              </ul>
            )}
            {found.hidden > 0 && (
              <div>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void run(showHiddenJobs)}
                >
                  Show hidden jobs ({found.hidden})
                </button>
              </div>
            )}
          </section>
          {leftOut.length > 0 && <LeftOut jobs={leftOut} />}
          <AddCompanies onAdd={(companies) => run(() => addCompanies(companies))} />
          {found.hidden_companies.length > 0 && (
            <HiddenCompanies
              companies={found.hidden_companies}
              onShow={(name) => void run(() => changeCompany(name, "show"))}
            />
          )}
          {/* Last, as this list can be long. */}
          {links.length > 0 && (
            <Links
              jobs={links}
              onChange={(job, action) => void run(() => changeLink(job, action))}
              onHideCompany={(name) => void run(() => changeCompany(name, "hide"))}
            />
          )}
        </>
      )}
    </main>
  );
}

/** Text to compare, without capitals and punctuation. */
function plain(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

function keyOfJob({ company, id }: FoundJob): string {
  return `${company}/${id}`;
}

function Suited({
  job,
  batched,
  picked,
  onPick,
  onApply,
  onHide,
  onHideCompany,
}: {
  job: FoundJob;
  batched: boolean;
  picked: boolean;
  onPick: (add: boolean) => void;
  onApply: () => void;
  onHide: () => void;
  onHideCompany: () => void;
}) {
  const name = `${job.title} at ${job.company_name}`;
  return (
    <li>
      <div className="role-title">
        <div>
          <h3>
            <a href={job.url} target="_blank" rel="noreferrer">
              {job.title}
            </a>
          </h3>
          <p>
            {job.company_name}, {job.location}
          </p>
        </div>
        <div className="actions">
          <button type="button" aria-label={`Apply: ${name}`} onClick={onApply}>
            Apply
          </button>
          <button
            type="button"
            className="secondary"
            aria-label={`Hide: ${name}`}
            onClick={onHide}
          >
            Hide
          </button>
          <HideCompany name={job.company_name} title={job.title} onHide={onHideCompany} />
        </div>
      </div>
      <p className="meta">
        {job.experience ? `Asks for ${job.experience}` : "Experience not stated"} · Posted{" "}
        {showDay(job.posted)}
      </p>
      {job.skills.length > 0 && (
        <p className="meta">
          {job.skills.length} of your skills: {job.skills.join(", ")}
        </p>
      )}
      {job.wait && <p className="notice warning">{job.wait}</p>}
      {batched ? (
        <p className="meta">In your batch</p>
      ) : (
        <label className="tick">
          <input
            type="checkbox"
            aria-label={`Prepare: ${name}`}
            checked={picked}
            onChange={(event) => onPick(event.target.checked)}
          />
          Prepare this form
        </label>
      )}
    </li>
  );
}

function Links({
  jobs,
  onChange,
  onHideCompany,
}: {
  jobs: LinkJob[];
  onChange: (job: LinkJob, action: "hide" | "applied") => void;
  onHideCompany: (name: string) => void;
}) {
  return (
    <section>
      <div className="role-title">
        <h2 id="links" tabIndex={-1}>
          Link only: {jobs.length} on other sites
        </h2>
        <button type="button" className="secondary" onClick={openDetails}>
          Copy my details
        </button>
      </div>
      <p>
        Found through freehire.me and job alerts. NextLeap can't fill in these forms. Open
        the job, apply there, and choose I applied to keep track of it. Copy my details
        opens a small window to keep beside the form.
      </p>
      <ul className="roles">
        {jobs.map((job) => (
          <li key={job.id}>
            <div className="role-title">
              <div>
                <h3>
                  <a href={job.url} target="_blank" rel="noreferrer">
                    {job.title}
                  </a>
                </h3>
                <p>{[job.company_name, job.location].filter(Boolean).join(", ")}</p>
              </div>
              <div className="actions">
                <button
                  type="button"
                  aria-label={`I applied: ${job.title} at ${job.company_name}`}
                  onClick={() => onChange(job, "applied")}
                >
                  I applied
                </button>
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Hide: ${job.title} at ${job.company_name}`}
                  onClick={() => onChange(job, "hide")}
                >
                  Hide
                </button>
                <HideCompany
                  name={job.company_name}
                  title={job.title}
                  onHide={() => onHideCompany(job.company_name)}
                />
              </div>
            </div>
            <p className="meta">
              {job.experience ? `Asks for ${job.experience}` : "Experience not stated"} ·
              From {job.source}, {showDay(job.posted)}
            </p>
            {job.skills.length > 0 && (
              <p className="meta">
                {job.skills.length} of your skills: {job.skills.join(", ")}
              </p>
            )}
            {job.wait && <p className="notice warning">{job.wait}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function HideCompany({
  name,
  title,
  onHide,
}: {
  name: string;
  title: string;
  onHide: () => void;
}) {
  return (
    <button
      type="button"
      className="secondary"
      aria-label={`Hide company: ${name}, ${title}`}
      onClick={onHide}
    >
      Hide company
    </button>
  );
}

function HiddenCompanies({
  companies,
  onShow,
}: {
  companies: HiddenCompany[];
  onShow: (name: string) => void;
}) {
  return (
    <section>
      <details>
        <summary>Hidden companies ({companies.length})</summary>
        <p>Their jobs aren't shown here, and NextLeap prepares no forms for them.</p>
        <ul className="roles">
          {companies.map(({ name, is_employer }) => (
            <li key={name}>
              <div className="role-title">
                <span>
                  {name}
                  {is_employer && " (you work here)"}
                </span>
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Show again: ${name}`}
                  onClick={() => onShow(name)}
                >
                  Show again
                </button>
              </div>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

/** Lets the user see that no good job was left out by a rule. */
function LeftOut({ jobs }: { jobs: FoundJob[] }) {
  return (
    <section>
      <h2>Left out</h2>
      {Object.entries(REASONS).map(([reason, title]) => {
        const group = jobs.filter((job) => job.left_out === reason);
        if (group.length === 0) return null;
        return (
          <details key={reason}>
            <summary>
              {title} ({group.length})
            </summary>
            <ul>
              {group.map((job) => (
                <li key={`${job.company}/${job.id}`}>
                  <a href={job.url} target="_blank" rel="noreferrer">
                    {job.title}
                  </a>
                  , {job.company_name}
                  {job.experience && ` (${job.experience})`}
                </li>
              ))}
            </ul>
          </details>
        );
      })}
    </section>
  );
}

function AddCompanies({ onAdd }: { onAdd: (companies: Company[]) => Promise<void> }) {
  const [names, setNames] = useState<string[]>([]);
  const [matches, setMatches] = useState<CompanyMatch[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const wanted = names.map((name) => name.trim()).filter(Boolean);
  const available = matches.flatMap(({ company, already_added }) =>
    company && !already_added ? [company] : [],
  );
  const missing = matches.filter((match) => !match.company).map((match) => match.query);

  async function lookUp(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      setMatches(await lookUpCompanies(wanted));
      setChosen([]);
    } catch (reason) {
      setMessage((reason as Error).message);
    }
    setBusy(false);
  }

  async function add() {
    setBusy(true);
    await onAdd(available.filter((company) => chosen.includes(keyOf(company))));
    setBusy(false);
    setMatches([]);
    setNames([]);
    setMessage("Added. Find jobs again to include them.");
  }

  return (
    <section>
      <details>
        <summary>Add companies</summary>
        <form onSubmit={lookUp}>
          <fieldset className="plain" disabled={busy}>
            <LinesField
              label="Company names or job links"
              hint="One per line. NextLeap looks on Greenhouse, Lever and Ashby."
              value={names}
              onChange={setNames}
            />
            <p>
              <button disabled={wanted.length === 0}>
                {busy ? "Looking…" : "Look up"}
              </button>
            </p>
          </fieldset>
        </form>
        {message && <p role="status">{message}</p>}
        {matches.length > 0 && (
          <fieldset className="checks" disabled={busy}>
            <legend>Choose the ones you meant</legend>
            {matches.map(
              ({ query, company, jobs, jobs_in_place, already_added }) =>
                company && (
                  <label key={`${query}/${keyOf(company)}`}>
                    <input
                      type="checkbox"
                      disabled={already_added}
                      checked={already_added || chosen.includes(keyOf(company))}
                      onChange={(event) =>
                        setChosen(
                          event.target.checked
                            ? [...chosen, keyOf(company)]
                            : chosen.filter((key) => key !== keyOf(company)),
                        )
                      }
                    />
                    {company.name} on {SITES[company.site]}: {jobs} open jobs, {jobs_in_place} where you want to
                    work{already_added && " (already added)"}
                  </label>
                ),
            )}
            {missing.length > 0 && <p>Not found on Greenhouse, Lever or Ashby: {missing.join(", ")}</p>}
            {available.length > 0 && (
              <button type="button" disabled={chosen.length === 0} onClick={add}>
                Add
              </button>
            )}
          </fieldset>
        )}
      </details>
    </section>
  );
}

function keyOf({ site, id }: Company): string {
  return `${site}/${id}`;
}

function describe({ searched_at, companies, jobs }: Jobs): string {
  if (!searched_at) return `NextLeap knows ${companies} companies to start with.`;
  return `Checked ${jobs.length} jobs in your locations on ${showDay(searched_at)}. Best matches first.`;
}
