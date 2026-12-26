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
  kind: "text" | "long_text" | "choice" | "choices" | "search" | "file" | "consent";
  options: string[];
  values: string[];
  status: Status;
  note: string;
}

export interface Job {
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

export function readApplication(link: string): Promise<PreparedForm> {
  return request("/api/applications/read", json("POST", { link }));
}

/** Save the answers and open the filled form in its own window. */
export function fillApplication(
  job: Job,
  answers: Record<string, string[]>,
): Promise<FillResult> {
  return request(
    "/api/applications/fill",
    json("POST", { company: job.company, job_id: job.id, answers }),
  );
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

/** Send a request, and throw an Error with a message to show if it fails. */
async function request<T>(url: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("Can't reach NextLeap. Check that the backend is running.");
  }
  if (response.ok) return response.json();

  const body = await response.json().catch(() => null);
  throw new Error(
    typeof body?.detail === "string"
      ? body.detail
      : "Something went wrong. Check your entries and try again.",
  );
}
