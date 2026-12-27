import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Profile } from "./api";
import { ProfilePage } from "./ProfilePage";

const PROFILE: Profile = {
  personal: {
    name: "Asha Rao",
    email: "asha@example.com",
    phone: null,
    links: ["https://example.com/asha"],
  },
  resume: {
    summary: "Engineer from Pune.",
    location: null,
    experience: [],
    projects: [
      {
        name: "Trail Finder",
        context: null,
        date: null,
        link: "javascript:alert(1)",
        highlights: [],
      },
    ],
    skills: [],
    achievements: [],
    education: [],
  },
  details: {
    gender: null,
    notice_period_days: null,
    current_ctc_lpa: null,
    expected_ctc_lpa: null,
    work_authorization: null,
    relocate: null,
    preferred_locations: [],
  },
  search: {
    roles: [
      {
        title: "Web Developer",
        similar_titles: ["Frontend Developer"],
        evidence: ["Built a hiking map."],
        added_by: "resume",
        rating: { level: "Good", has: ["JavaScript"], missing: ["CSS", "Testing"] },
      },
    ],
    removed: [],
    suggested_from: "2026-01-01T00:00:00Z",
  },
  resume_updated_at: "2026-01-01T00:00:00Z",
  resume_name: "asha-cv.pdf",
  experience_months: 29,
  updated_at: "2026-01-01T00:00:00Z",
};
const PDF = new File(["%PDF"], "cv.pdf", { type: "application/pdf" });

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("confirm", vi.fn(() => true));
});

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
});

function reply(body: unknown, status = 200) {
  fetchMock.mockResolvedValueOnce(Response.json(body, { status }));
}

function field<T extends HTMLElement = HTMLInputElement>(label: string) {
  return screen.getByLabelText<T>(label);
}

function sentBody() {
  return JSON.parse(fetchMock.mock.lastCall![1]!.body as string);
}

async function openPage(profile = PROFILE) {
  reply(profile);
  render(<ProfilePage />);
  await screen.findByRole("heading", { name: "Asha Rao" });
}

test("first visit uploads a resume and shows warnings", async () => {
  reply(null);
  render(<ProfilePage />);
  await screen.findByRole("heading", { name: "Add your resume" });
  expect(screen.queryByText("Your details")).toBeNull();

  reply({ profile: PROFILE, warnings: ["Not in the resume: Rust"] });
  await userEvent.upload(field("Resume (PDF, up to 5 MB)"), PDF);
  await userEvent.click(screen.getByRole("button", { name: "Upload resume" }));

  await screen.findByText("Not in the resume: Rust");
  expect(field("Name").value).toBe("Asha Rao");
  expect(screen.getByText("Engineer from Pune.")).toBeTruthy();
  expect(confirm).not.toHaveBeenCalled();
});

test("saves edited contact and details", async () => {
  await openPage();
  const save = screen.getByRole<HTMLButtonElement>("button", { name: "Save" });
  expect(save.disabled).toBe(true);

  await userEvent.type(field("Phone"), " 555 0100 ");
  await userEvent.type(field("Notice period"), "60");
  await userEvent.type(field("Expected CTC"), "24.5");
  await userEvent.selectOptions(field<HTMLSelectElement>("Willing to relocate"), "No");
  await userEvent.type(field("Preferred locations"), "Bengaluru{enter}Remote{enter}");
  screen.getByText("You have unsaved changes.");

  reply({ ...PROFILE, details: { ...PROFILE.details, notice_period_days: 60 } });
  await userEvent.click(save);
  await screen.findByText("Saved.");
  expect(sentBody()).toEqual({
    personal: { ...PROFILE.personal, phone: "555 0100" },
    details: {
      ...PROFILE.details,
      notice_period_days: 60,
      expected_ctc_lpa: 24.5,
      relocate: false,
      preferred_locations: ["Bengaluru", "Remote"],
    },
    search: PROFILE.search,
  });
});

test("clearing an answer saves it as unanswered", async () => {
  await openPage();
  await userEvent.selectOptions(field<HTMLSelectElement>("Gender"), "Female");
  await userEvent.selectOptions(field<HTMLSelectElement>("Gender"), "Not answered");
  await userEvent.clear(field("Email"));
  reply(PROFILE);
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText("Saved.");
  expect(sentBody().details.gender).toBeNull();
  expect(sentBody().personal.email).toBeNull();
});

test("a failed save keeps what was typed", async () => {
  await openPage();
  await userEvent.type(field("Phone"), "555 0100");
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Check that the backend is running");
  expect(field("Phone").value).toBe("555 0100");
  screen.getByText("You have unsaved changes.");
});

test("a new resume keeps details that are not saved yet", async () => {
  await openPage();
  await userEvent.type(field("Notice period"), "60");
  await userEvent.upload(field("Resume (PDF, up to 5 MB)"), PDF);
  reply({
    profile: { ...PROFILE, personal: { ...PROFILE.personal, name: "Asha R" } },
    warnings: [],
  });
  await userEvent.click(screen.getByRole("button", { name: "Upload resume" }));
  await waitFor(() => expect(field("Name").value).toBe("Asha R"));
  expect(field("Notice period").value).toBe("60");
});

test("shows which resume is used and when it was uploaded", async () => {
  await openPage({ ...PROFILE, resume_updated_at: "2026-03-01T14:05:00" });
  const line = screen.getByText(/^Current resume/);
  expect(line.textContent).toBe(
    "Current resume: asha-cv.pdf, uploaded 1 Mar 2026, 14:05",
  );
});

test("shows only the date of a resume whose name wasn't kept", async () => {
  await openPage({
    ...PROFILE,
    resume_name: null,
    resume_updated_at: "2026-03-01T14:05:00",
  });
  const line = screen.getByText(/^Current resume/);
  expect(line.textContent).toBe("Current resume: uploaded 1 Mar 2026, 14:05");
});

test("declining to replace the resume uploads nothing", async () => {
  await openPage();
  vi.mocked(confirm).mockReturnValueOnce(false);
  await userEvent.upload(field("Resume (PDF, up to 5 MB)"), PDF);
  await userEvent.click(screen.getByRole("button", { name: "Upload resume" }));
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

test("shows the backend's message when an upload fails", async () => {
  await openPage();
  reply({ detail: "resume.pdf has no readable text." }, 422);
  await userEvent.upload(field("Resume (PDF, up to 5 MB)"), PDF);
  await userEvent.click(screen.getByRole("button", { name: "Upload resume" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("resume.pdf has no readable text.");
});

test("project links can only open websites", async () => {
  await openPage();
  const link = screen.getByRole<HTMLAnchorElement>("link", { name: "View project" });
  expect(link.href).toMatch(/^https:|^$/);
  expect(link.getAttribute("href")).toBe("https://javascript:alert(1)");
});

test("shows roles with the reasons and experience", async () => {
  await openPage();
  screen.getByText("About 2 years 5 months of experience.");
  screen.getByText("Also searches for Frontend Developer");
  screen.getByText("Built a hiking map.");
  screen.getByText("Good match");
  screen.getByText("In your resume: JavaScript");
  screen.getByText("Not found: CSS, Testing");
  expect(screen.queryByText(/earlier resume/)).toBeNull();
});

test("adds and removes roles", async () => {
  await openPage();
  await userEvent.click(screen.getByRole("button", { name: "Remove Web Developer" }));
  screen.getByText(/Won't be suggested again: Web Developer/);
  const rated = {
    title: "Data Engineer",
    similar_titles: ["ETL Developer", "web developer"],
    evidence: [],
    added_by: "you",
    rating: { level: "Weak", has: [], missing: ["SQL"] },
  };
  reply(rated);
  await userEvent.type(field("Add a role"), "Data Engineer{enter}");
  await screen.findByText("Weak match");
  expect(sentBody()).toEqual({ title: "Data Engineer" });
  await userEvent.type(field("Add a role"), "data engineer");
  screen.getByText("data engineer is already in the list.");
  expect(fetchMock).toHaveBeenCalledTimes(2);

  reply(PROFILE);
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText("Saved.");
  expect(sentBody().search).toEqual({
    ...PROFILE.search,
    // A title the user removed doesn't come back as a similar one.
    roles: [{ ...rated, similar_titles: ["ETL Developer"] }],
    removed: ["Web Developer"],
  });
});

test("a role stays when it can't be rated", async () => {
  await openPage();
  reply({ detail: "Groq's free limit is reached." }, 502);
  await userEvent.type(field("Add a role"), "Data Engineer{enter}");
  expect((await screen.findByRole("alert")).textContent).toContain("free limit");
  screen.getByRole("heading", { name: "Data Engineer" });
  screen.getByText("Choose Suggest roles to rate the roles without a match.");
});

test("adding a removed role brings it back", async () => {
  await openPage({ ...PROFILE, search: { ...PROFILE.search, removed: ["Tester"] } });
  reply({ detail: "No rating." }, 502);
  await userEvent.type(field("Add a role"), "tester");
  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  screen.getByRole("heading", { name: "tester" });
  expect(screen.queryByText(/Won't be suggested again/)).toBeNull();
});

test("suggests roles once changes are saved", async () => {
  await openPage({ ...PROFILE, search: { ...PROFILE.search, roles: [] } });
  const suggest = screen.getByRole<HTMLButtonElement>("button", {
    name: "Suggest roles",
  });
  await userEvent.type(field("Phone"), "5");
  expect(suggest.disabled).toBe(true);
  await userEvent.clear(field("Phone"));

  reply(PROFILE);
  await userEvent.click(suggest);
  await screen.findByRole("heading", { name: "Web Developer" });
});

test("failed suggestions keep the current roles", async () => {
  await openPage();
  reply({ detail: "Groq's free limit is reached." }, 502);
  await userEvent.click(screen.getByRole("button", { name: "Suggest roles" }));
  expect((await screen.findByRole("alert")).textContent).toContain("free limit");
  screen.getByRole("heading", { name: "Web Developer" });
});

test("says when roles or experience need attention", async () => {
  await openPage({
    ...PROFILE,
    resume_updated_at: "2026-02-02T00:00:00Z",
    experience_months: null,
  });
  screen.getByText(/came from an earlier resume/);
  screen.getByText(/couldn't be worked out/);
});

test("offers the saved profile for the browser extension", async () => {
  await openPage();
  const link = screen.getByRole("link", { name: "Download for AutoInternship" });
  expect(link.getAttribute("href")).toBe("/api/profile/autointernship");
  expect(screen.queryByText(/Save your changes first/)).toBeNull();
  await userEvent.type(field("Notice period"), "60");
  expect(screen.getByText(/Save your changes first/)).toBeTruthy();
});

test("scrolling can't change a number", async () => {
  await openPage();
  const pay = field("Current CTC");
  await userEvent.type(pay, "17.15");
  expect(document.activeElement).toBe(pay);
  // A browser changes a number by scrolling only while its field is active.
  fireEvent.wheel(pay);
  expect(document.activeElement).not.toBe(pay);
  expect(pay.value).toBe("17.15");
});
