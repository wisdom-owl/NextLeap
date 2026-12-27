/** Calls to the backend. The types mirror its profile and application data. */

export interface Personal {
  name: string | null;
  email: string | null;
  phone: string | null;
  links: string[];
}

export const GENDERS = ["Female", "Male", "Non-binary", "Prefer not to say"] as const;

export interface Details {
  gender: (typeof GENDERS)[number] | null;
  notice_period_days: number | null;
  current_ctc_lpa: number | null;
  expected_ctc_lpa: number | null;
  work_authorization: string | null;
  relocate: boolean | null;
  preferred_locations: string[];
}

export interface Resume {
  summary: string | null;
  location: string | null;
  experience: {
    company: string;
    title: string | null;
    location: string | null;
    start: string | null;
    end: string | null;
    projects: { name: string; highlights: string[] }[];
    highlights: string[];
  }[];
  projects: {
    name: string;
    context: string | null;
    date: string | null;
    link: string | null;
    highlights: string[];
  }[];
  skills: { group: string | null; items: string[] }[];
  achievements: string[];
  education: {
    institution: string;
    degree: string | null;
    date: string | null;
    grade: string | null;
    notes: string[];
  }[];
}

/** How much of what a role usually asks for is in the resume. */
export interface Rating {
  level: "Strong" | "Good" | "Partial" | "Weak";
  has: string[];
  missing: string[];
}

export interface Role {
  title: string;
  similar_titles: string[];
  evidence: string[];
  added_by: "resume" | "you";
  /** Null until the AI has looked at it. */
  rating: Rating | null;
}

export interface Search {
  roles: Role[];
  removed: string[];
  suggested_from: string | null;
}

/** The parts of a profile the user edits. */
export interface Editable {
  personal: Personal;
  details: Details;
  search: Search;
}

export interface Profile extends Editable {
  resume: Resume;
  resume_updated_at: string | null;
  /** The uploaded file's name. Null if it was uploaded before names were kept. */
  resume_name: string | null;
  /** Worked out from the job dates. Null if a date can't be read. */
  experience_months: number | null;
  updated_at: string;
}

export function getProfile(): Promise<Profile | null> {
  return request("/api/profile");
}

export function uploadResume(
  file: File,
): Promise<{ profile: Profile; warnings: string[] }> {
  const body = new FormData();
  body.append("file", file);
  return request("/api/resume", { method: "POST", body });
}

export function suggestRoles(): Promise<Profile> {
  return request("/api/roles/suggest", { method: "POST" });
}

/** Rate a role and find similar titles, without saving it. */
export function rateRole(title: string): Promise<Role> {
  return request("/api/roles/rate", json("POST", { title }));
}

export function saveProfile({ personal, details, search }: Editable): Promise<Profile> {
  return request("/api/profile", json("PUT", { personal, details, search }));
}

export type Status = "ready" | "check" | "ask" | "optional" | "form";

export interface Question {
  id: string;
  label: string;
  description: string;
  required: boolean;
  kind:
    | "text"
    | "long_text"
    | "number"
    | "date"
    | "choice"
    | "choices"
    | "search"
    | "file"
    | "consent"
    | "other";
  options: string[];
  values: string[];
  status: Status;
  note: string;
}

/** The application systems NextLeap can use. */
export const SITES = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" };
export type Site = keyof typeof SITES;

export interface Job {
  site: Site;
  company: string;
  id: string;
  company_name: string;
  title: string;
  location: string;
}

export interface PreparedForm {
  job: Job;
  url: string;
  questions: Question[];
  warning: string;
  /** What may rule the user out, each with the reason. */
  dealbreakers: string[];
}

export interface FillResult {
  filled: number;
  problems: { question: string; reason: string }[];
}

/** `anyway` applies to a company again before the waiting time is over. */
export function readApplication(link: string, anyway: boolean): Promise<PreparedForm> {
  return request("/api/applications/read", json("POST", { link, anyway }));
}

/** Save the answers and open the filled form in its own window. */
export function fillApplication(
  job: Job,
  answers: Record<string, string[]>,
  anyway: boolean,
): Promise<FillResult> {
  return request(
    "/api/applications/fill",
    json("POST", {
      site: job.site,
      company: job.company,
      job_id: job.id,
      answers,
      anyway,
    }),
  );
}

export interface Application {
  company: string;
  job_id: string;
  company_name: string;
  title: string;
  location: string;
  url: string;
  status: "open" | "applied" | "not_submitted" | "unsure";
  date: string;
  /** What the company answered. */
  reply: Reply;
}

export type Reply = "none" | "interview" | "offer" | "rejected";

/** How often one kind of job got a reply. */
export interface ReplyCount {
  name: string;
  applied: number;
  /** Including the ones that ended with an offer or a rejection. */
  interviews: number;
  rejected: number;
  no_reply: number;
}

export interface Limits {
  same_role_days: number;
  other_role_days: number;
}

export interface Applications {
  limits: Limits;
  applications: Application[];
  /** Empty until there are enough applications to compare. */
  replies: { title: string; counts: ReplyCount[] }[];
}

export const EXCEL_URL = "/api/applications/excel";

/** The saved profile, as a backup file of the AutoInternship browser extension. */
export const AUTOINTERNSHIP_URL = "/api/profile/autointernship";

/** A detail of the user, to copy into a form. */
export interface Detail {
  label: string;
  text: string;
  /** What to look out for before using it, or empty. */
  note: string;
}

export interface DetailGroup {
  title: string;
  details: Detail[];
}

export function getDetails(): Promise<DetailGroup[]> {
  return request("/api/profile/details");
}

export function getApplications(): Promise<Applications> {
  return request("/api/applications");
}

export function setApplicationStatus(
  { company, job_id }: Application,
  status: "applied" | "not_submitted",
): Promise<Applications> {
  const path = [company, job_id].map(encodeURIComponent).join("/");
  return request(`/api/applications/${path}`, json("PUT", { status }));
}

export function setReply({ company, job_id }: Application, reply: Reply) {
  const path = [company, job_id].map(encodeURIComponent).join("/");
  return request<Applications>(`/api/applications/${path}/reply`, json("PUT", { reply }));
}

export function saveLimits(limits: Limits): Promise<Applications> {
  return request("/api/applications/limits", json("PUT", limits));
}

export interface FoundJob {
  company: string;
  id: string;
  company_name: string;
  title: string;
  location: string;
  posted: string;
  /** A link that both the Apply page and a browser can open. */
  url: string;
  /** Why it doesn't suit the user, or null if it does. */
  left_out: "role" | "level" | "experience" | null;
  experience: string;
  skills: string[];
  /** Set if the user applied to this company recently. */
  wait: string;
  /** The preferred locations that it is in. */
  places: string[];
}

/** A job that the user applies for on the job site. */
export interface LinkJob {
  id: string;
  /** The site the job is on, such as "Naukri". */
  source: string;
  title: string;
  company_name: string;
  location: string;
  experience: string;
  url: string;
  skills: string[];
  posted: string;
  wait: string;
  /** The preferred locations that it is in. */
  places: string[];
}

export interface HiddenCompany {
  name: string;
  /** Hidden by NextLeap, because the user works there. */
  is_employer: boolean;
}

export interface Jobs {
  searched_at: string | null;
  outdated: boolean;
  companies: number;
  unreachable: string[];
  hidden: number;
  jobs: FoundJob[];
  links: LinkJob[];
  /** Why the last search for links failed, or empty. */
  links_problem: string;
  /** The preferred locations, the main one first. */
  places: string[];
  /** Their jobs are left out. */
  hidden_companies: HiddenCompany[];
  /** The ones already in the batch, as "company/id". */
  batched: string[];
  /** The best ones for the next batch. */
  suggested: string[];
}

/** Where a question is asked. */
export interface Place {
  company: string;
  job_id: string;
  question_id: string;
}

/** A question asked once for every form that has it. */
export interface SharedQuestion {
  question: Question;
  values: string[];
  places: Place[];
  companies: string[];
}

export interface BatchJob {
  job: Job;
  url: string;
  status:
    | "waiting"
    | "preparing"
    | "needs_you"
    | "ready"
    | "skipped"
    | "failed"
    | "opening"
    | "open"
    | "applied"
    | "not_submitted"
    | "unsure";
  reason: string;
  warning: string;
  dealbreakers: string[];
  problems: FillResult["problems"];
}

export interface Batch {
  items: BatchJob[];
  /** Whether the next form opens by itself. */
  reviewing: boolean;
  /** Until when the AI's free limit is used up. */
  ai_from: string | null;
  /** The profile changed after some forms were prepared. */
  outdated: boolean;
  questions: SharedQuestion[];
  checks: SharedQuestion[];
}

export function getBatch(): Promise<Batch> {
  return request("/api/batch");
}

/** Prepare the forms of these jobs in the background. */
export function addToBatch(jobs: FoundJob[]): Promise<Batch> {
  const keys = jobs.map(({ company, id }) => ({ company, id }));
  return request("/api/batch", json("POST", keys));
}

export function answerBatch(
  answers: { places: Place[]; values: string[] }[],
): Promise<Batch> {
  return request("/api/batch/answers", json("PUT", answers));
}

/** Try the failed jobs again, and use a changed profile for the others. */
export function prepareBatchAgain(): Promise<Batch> {
  return request("/api/batch/again", { method: "PUT" });
}

export function setReviewing(reviewing: boolean): Promise<Batch> {
  return request("/api/batch/reviewing", json("PUT", { reviewing }));
}

export function changeBatchJob(
  { company, id }: Job,
  action: "again" | "open" | "skip" | "unskip",
): Promise<Batch> {
  const path = [company, id, action].map(encodeURIComponent).join("/");
  return request(`/api/batch/${path}`, { method: "PUT" });
}

export function removeFromBatch({ company, id }: Job): Promise<Batch> {
  const path = [company, id].map(encodeURIComponent).join("/");
  return request(`/api/batch/${path}`, { method: "DELETE" });
}

export interface Company {
  site: Site;
  id: string;
  name: string;
}

export interface CompanyMatch {
  query: string;
  company: Company | null;
  jobs: number;
  jobs_in_place: number;
  already_added: boolean;
}

export function getJobs(): Promise<Jobs> {
  return request("/api/jobs");
}

export function findJobs(): Promise<Jobs> {
  return request("/api/jobs/find", { method: "POST" });
}

export function hideJob({ company, id }: FoundJob): Promise<Jobs> {
  const path = [company, id].map(encodeURIComponent).join("/");
  return request(`/api/jobs/hidden/${path}`, { method: "PUT" });
}

export function changeLink({ id }: LinkJob, action: "hide" | "applied"): Promise<Jobs> {
  return request(`/api/jobs/links/${id}/${action}`, { method: "PUT" });
}

/** Hide all jobs of a company, or show them again. */
export function changeCompany(name: string, action: "hide" | "show"): Promise<Jobs> {
  return request(`/api/companies/${action}`, json("PUT", { name }));
}

export function showHiddenJobs(): Promise<Jobs> {
  return request("/api/jobs/hidden", { method: "DELETE" });
}

/** Look companies up by name or job link, for the user to confirm. */
export function lookUpCompanies(names: string[]): Promise<CompanyMatch[]> {
  return request("/api/companies/look-up", json("POST", { names }));
}

export function addCompanies(companies: Company[]): Promise<Jobs> {
  return request("/api/companies", json("POST", companies));
}

export interface Nightly {
  /** The time is on this computer's clock, such as "21:00:00". */
  schedule: { enabled: boolean; at: string };
  next_run: string | null;
  running: boolean;
  starts_with_windows: boolean;
  /** Newest first. */
  reports: { name: string; made_at: string }[];
  /** The last weekly look for new companies. */
  company_update: { at: string; added: number; problem: string } | null;
  updating_companies: boolean;
}

export interface ReportLine {
  company: string;
  job_id: string;
  company_name: string;
  title: string;
  url: string;
  why: string;
  at: string;
}

export interface Report {
  made_at: string;
  since: string | null;
  applied: ReportLine[];
  not_applied: ReportLine[];
  unsure: ReportLine[];
  tried_again: number;
  worked_again: ReportLine[];
  jobs_found: number;
  prepared: ReportLine[];
  ready: number;
  needs_you: number;
  still_preparing: number;
  questions: string[];
  missing_details: string[];
  problems: string[];
}

export function getNightly(): Promise<Nightly> {
  return request("/api/nightly");
}

export function saveSchedule(schedule: Nightly["schedule"]): Promise<Nightly> {
  return request("/api/nightly", json("PUT", schedule));
}

export function setStartWithWindows(wanted: boolean): Promise<Nightly> {
  return request("/api/nightly/windows", json("PUT", { wanted }));
}

export function runNightly(): Promise<Nightly> {
  return request("/api/nightly/run", { method: "POST" });
}

/** Look for new companies in the background, without waiting for Monday. */
export function lookForCompanies(): Promise<Nightly> {
  return request("/api/nightly/companies", { method: "POST" });
}

export function getReport(name: string): Promise<Report> {
  return request(`/api/reports/${name}`);
}

export function reportExcelUrl(name: string): string {
  return `/api/reports/${name}/excel`;
}

/** Returns false if NextLeap was started in a way that it can't stop itself. */
export function stopNextLeap(): Promise<boolean> {
  return request("/api/stop", { method: "POST" });
}

/** A request that failed, with a message to show. */
export class RequestError extends Error {
  /** Set when the user may repeat the request with `anyway`. */
  readonly canContinue: boolean;

  constructor(message: string, canContinue = false) {
    super(message);
    this.canContinue = canContinue;
  }
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

/** Send a request, and throw a RequestError if it fails. */
async function request<T>(url: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new RequestError("Can't reach NextLeap. Check that the backend is running.");
  }
  if (response.ok) return response.json();

  const body = await response.json().catch(() => null);
  throw new RequestError(
    typeof body?.detail === "string"
      ? body.detail
      : "Something went wrong. Check your entries and try again.",
    body?.can_continue === true,
  );
}
