import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Nightly, Report, ReportLine } from "./api";
import { ReportPage } from "./ReportPage";

const NIGHTLY: Nightly = {
  schedule: { enabled: false, at: "21:00:00" },
  next_run: null,
  running: false,
  starts_with_windows: false,
  reports: [
    { name: "2026-01-06-210000", made_at: "2026-01-06T21:00:00Z" },
    { name: "2026-01-05-210000", made_at: "2026-01-05T21:00:00Z" },
  ],
  company_update: null,
  updating_companies: false,
};

function line(company: string, why = ""): ReportLine {
  return {
    company,
    job_id: "1",
    company_name: company,
    title: `Engineer at ${company}`,
    url: "https://jobs.example/1",
    why,
    at: "2026-01-06T20:00:00Z",
  };
}

const REPORT: Report = {
  made_at: "2026-01-06T21:00:00Z",
  since: null,
  applied: [line("Acorn")],
  not_applied: [line("Birch", "This job isn't open anymore.")],
  unsure: [],
  tried_again: 2,
  worked_again: [line("Cedar")],
  jobs_found: 4,
  prepared: [],
  ready: 1,
  needs_you: 2,
  still_preparing: 0,
  questions: ["Notice period?"],
  missing_details: ["Expected pay"],
  problems: [],
};

const fetchMock = vi.fn<typeof fetch>();
const sent = () =>
  fetchMock.mock.calls
    .filter(([, options]) => options?.method)
    .map(([url, options]) => [
      `${options?.method} ${url}`,
      options?.body ? JSON.parse(String(options.body)) : null,
    ]);

let nightly: Nightly;

beforeEach(() => {
  nightly = NIGHTLY;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    if (url === "/api/stop") return Response.json(true);
    return Response.json(String(url).startsWith("/api/reports/") ? REPORT : nightly);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(cleanup);

test("shows the latest report", async () => {
  render(<ReportPage visible />);
  expect(await screen.findByRole("heading", { name: "Applied (1)" })).toBeTruthy();
  expect(screen.getByText("This job isn't open anymore.")).toBeTruthy();
  expect(screen.getByText("1 of 2 can be filled in now.")).toBeTruthy();
  expect(screen.getByText("Notice period?")).toBeTruthy();
  expect(screen.getByText(/Expected pay/)).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /Not sure/ })).toBeNull();
  expect(screen.getByRole("link", { name: "Download Excel" }).getAttribute("href")).toBe(
    "/api/reports/2026-01-06-210000/excel",
  );
});

test("says what came of the weekly look for companies", async () => {
  nightly = {
    ...NIGHTLY,
    company_update: { at: "2026-01-05T21:00:00Z", added: 12, problem: "" },
  };
  const { unmount } = render(<ReportPage visible />);
  expect(await screen.findByText(/12 added\. Find jobs includes them/)).toBeTruthy();
  unmount();
  nightly = {
    ...NIGHTLY,
    company_update: { at: "2026-01-05T21:00:00Z", added: 0, problem: "No list." },
  };
  render(<ReportPage visible />);
  expect(await screen.findByText(/failed on .*: No list\./)).toBeTruthy();
});

test("looks for new companies when asked", async () => {
  render(<ReportPage visible />);
  const button = await screen.findByRole("button", { name: "Look for new companies now" });
  nightly = { ...NIGHTLY, updating_companies: true };
  await userEvent.click(button);
  expect(sent()).toEqual([["POST /api/nightly/companies", null]]);
  const busy = await screen.findByRole<HTMLButtonElement>("button", { name: "Looking…" });
  expect(busy.disabled).toBe(true);
  expect(screen.getByText(/This takes about 15 minutes/)).toBeTruthy();
});

test("shows an earlier report", async () => {
  render(<ReportPage visible />);
  await userEvent.selectOptions(
    await screen.findByLabelText("Show report"),
    "2026-01-05-210000",
  );
  expect(fetchMock.mock.calls.map(([url]) => url)).toContain(
    "/api/reports/2026-01-05-210000",
  );
});

test("saves only the settings that changed", async () => {
  render(<ReportPage visible />);
  await userEvent.click(await screen.findByLabelText("Run every night"));
  expect(screen.getByText(/only runs on days/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(sent()).toEqual([["PUT /api/nightly", { enabled: true, at: "21:00" }]]);
  await userEvent.click(screen.getByLabelText("Start NextLeap with Windows"));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(sent().at(-1)).toEqual(["PUT /api/nightly/windows", { wanted: true }]);
});

test("runs now, and can't be started twice", async () => {
  render(<ReportPage visible />);
  nightly = { ...NIGHTLY, running: true };
  await userEvent.click(await screen.findByRole("button", { name: "Run now" }));
  const button = await screen.findByRole("button", { name: "Running…" });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(sent()).toEqual([["POST /api/nightly/run", null]]);
});

test("stops NextLeap", async () => {
  render(<ReportPage visible />);
  await userEvent.click(await screen.findByRole("button", { name: "Stop NextLeap" }));
  expect(await screen.findByText(/NextLeap is stopped/)).toBeTruthy();
});
