import { cleanup, render, screen, waitFor } from "@testing-library/react";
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

async function openPage() {
  reply(PROFILE);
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
