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

export interface Role {
  title: string;
  similar_titles: string[];
  evidence: string[];
  added_by: "resume" | "you";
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
}

export interface Limits {
  same_role_days: number;
  other_role_days: number;
}

export interface Applications {
  limits: Limits;
  applications: Application[];
}

export const EXCEL_URL = "/api/applications/excel";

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
}

export interface Jobs {
  searched_at: string | null;
  outdated: boolean;
  companies: number;
  unreachable: string[];
  hidden: number;
  jobs: FoundJob[];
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
