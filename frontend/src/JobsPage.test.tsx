import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { FoundJob, Jobs, LinkJob } from "./api";
import { JobsPage } from "./JobsPage";

function job(id: string, change: Partial<FoundJob> = {}): FoundJob {
  return {
    company: "acorn",
    url: "https://jobs.example/acorn/1",
    id,
    company_name: "Acorn",
    title: `Job ${id}`,
    location: "Pune",
    posted: "2026-03-01T12:00:00Z",
    left_out: null,
    experience: "",
    skills: [],
    wait: "",
    ...change,
  };
}

const JOBS: Jobs = {
  searched_at: "2026-03-02T12:00:00Z",
  outdated: false,
  companies: 60,
  unreachable: [],
  hidden: 0,
  batched: [],
  suggested: [],
  links: [],
  links_problem: "",
  hidden_companies: [],
  jobs: [
    job("1", { experience: "2+ years", skills: ["Python", "SQL"] }),
    job("2", { wait: "You planned to wait until 24 Feb 2027." }),
    job("3", { left_out: "experience", experience: "8+ years" }),
  ],
};

const fetchMock = vi.fn<typeof fetch>();
const onApply = vi.fn();
const onPrepare = vi.fn();

beforeEach(() => vi.stubGlobal("fetch", fetchMock));

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  onApply.mockReset();
  onPrepare.mockReset();
});

function reply(body: unknown, status = 200) {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(body), { status }));
}

function open(jobs = JOBS) {
  reply(jobs);
  render(<JobsPage visible onApply={onApply} onPrepare={onPrepare} />);
  return userEvent.setup();
}

test("searches, and explains what was left out", async () => {
  const user = open({ ...JOBS, searched_at: null, jobs: [] });
  await screen.findByText("NextLeap knows 60 companies to start with.");
  reply({ ...JOBS, unreachable: ["Birch"] });
  await user.click(screen.getByRole("button", { name: "Find jobs" }));
  await screen.findByRole("heading", { name: "2 jobs suit you" });
  expect(screen.getByText("Asks for 2+ years · Posted 1 Mar 2026")).toBeTruthy();
  expect(screen.getByText("2 of your skills: Python, SQL")).toBeTruthy();
  expect(screen.getByText("You planned to wait until 24 Feb 2027.")).toBeTruthy();
  expect(screen.getByText("Ask for more experience (1)")).toBeTruthy();
  expect(screen.getByText("Couldn't read the jobs of 1 company")).toBeTruthy();
});

test("shows link-only jobs, and records the ones applied for", async () => {
  const link: LinkJob = {
    id: "abc",
    source: "Naukri",
    title: "Python Developer",
    company_name: "Birch",
    location: "Pune",
    experience: "2-4 Yrs",
    url: "https://jobs.example/birch",
    skills: ["Python"],
    posted: "2026-03-02T12:00:00Z",
    wait: "",
  };
  const user = open({ ...JOBS, links: [link], links_problem: "It is down." });
  await screen.findByRole("heading", { name: "Link only: 1 on other sites" });
  expect(screen.getByRole("link", { name: "Python Developer" }).getAttribute("href")).toBe(
    link.url,
  );
  expect(screen.getByText("Asks for 2-4 Yrs · From Naukri, 2 Mar 2026")).toBeTruthy();
  expect(screen.getByText("1 of your skills: Python")).toBeTruthy();
  expect(screen.getByText("It is down.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "1 more job on other sites" }));
  expect(document.activeElement?.textContent).toBe("Link only: 1 on other sites");
  const openWindow = vi.spyOn(window, "open").mockReturnValue(null);
  await user.click(screen.getByRole("button", { name: "Copy my details" }));
  expect(openWindow.mock.lastCall?.[0]).toBe("/#details");
  openWindow.mockRestore();
  reply(JOBS);
  await user.click(
    screen.getByRole("button", { name: "I applied: Python Developer at Birch" }),
  );
  expect(fetchMock.mock.lastCall?.[0]).toBe("/api/jobs/links/abc/applied");
  await waitFor(() => expect(screen.queryByText(/Link only/)).toBeNull());
});

test("prepares the ticked jobs, starting with the suggested ones", async () => {
  const other = { company: "birch", company_name: "Birch" };
  const jobs = [
    job("1"),
    job("2"),
    job("3", other),
    job("4", { ...other, wait: "Wait." }),
    job("5", { company: "cedar", company_name: "Cedar" }),
  ];
  const user = open({ ...JOBS, jobs, batched: ["cedar/5"], suggested: ["acorn/1", "birch/3"] });
  await screen.findByRole("button", { name: "Prepare 2 forms" });
  expect(screen.getByText("In your batch")).toBeTruthy();
  await user.click(screen.getByLabelText("Prepare: Job 3 at Birch"));
  await user.click(screen.getByLabelText("Prepare: Job 2 at Acorn"));
  reply({});
  await user.click(screen.getByRole("button", { name: "Prepare 2 forms" }));
  expect(fetchMock.mock.calls[1][1]!.body).toBe(
    '[{"company":"acorn","id":"1"},{"company":"acorn","id":"2"}]',
  );
  expect(onPrepare).toHaveBeenCalled();
});

test("applies to and hides jobs", async () => {
  const user = open();
  await user.click(await screen.findByRole("button", { name: "Apply: Job 1 at Acorn" }));
  expect(onApply).toHaveBeenCalledWith("https://jobs.example/acorn/1");
  reply({ ...JOBS, jobs: [JOBS.jobs[1]], hidden: 1 });
  await user.click(screen.getByRole("button", { name: "Hide: Job 1 at Acorn" }));
  await screen.findByRole("heading", { name: "1 job suits you" });
  expect(fetchMock.mock.calls[1][0]).toBe("/api/jobs/hidden/acorn/1");
  reply(JOBS);
  await user.click(screen.getByRole("button", { name: "Show hidden jobs (1)" }));
  await screen.findByRole("heading", { name: "2 jobs suit you" });
});

test("adds only the companies the user confirms", async () => {
  const user = open();
  await user.click(await screen.findByText("Add companies"));
  await user.type(screen.getByLabelText("Company names or job links"), "Cedar\nDate\nNo");
  const found = (id: string) => ({
    query: id,
    company: { site: "lever", id, name: id.toUpperCase() },
    jobs: 9,
    jobs_in_place: 2,
    already_added: false,
  });
  reply([found("cedar"), found("date"), { ...found("no"), company: null }]);
  await user.click(screen.getByRole("button", { name: "Look up" }));
  await user.click(await screen.findByLabelText(/^CEDAR on Lever: 9 open jobs/));
  expect(screen.getByText("Not found on Greenhouse, Lever or Ashby: no")).toBeTruthy();
  reply(JOBS);
  await user.click(screen.getByRole("button", { name: "Add" }));
  await screen.findByText("Added. Find jobs again to include them.");
  expect(fetchMock.mock.calls[2][1]!.body).toBe('[{"site":"lever","id":"cedar","name":"CEDAR"}]');
});

test("shows errors and keeps the list", async () => {
  const user = open();
  await screen.findByRole("heading", { name: "2 jobs suit you" });
  reply({ detail: "Could not reach Greenhouse." }, 422);
  await user.click(screen.getByRole("button", { name: "Find jobs" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Could not reach Greenhouse.");
  expect(screen.getByRole("button", { name: "Apply: Job 1 at Acorn" })).toBeTruthy();
});

test("hides a company, and shows it again", async () => {
  const user = open();
  const employer = { name: "Date Ltd", is_employer: true };
  reply({
    ...JOBS,
    jobs: [],
    hidden_companies: [employer, { name: "Acorn", is_employer: false }],
  });
  await user.click(
    await screen.findByRole("button", { name: "Hide company: Acorn, Job 1" }),
  );
  await user.click(await screen.findByText("Hidden companies (2)"));
  expect(screen.getByText("Date Ltd (you work here)")).toBeTruthy();
  expect(fetchMock.mock.lastCall?.[0]).toBe("/api/companies/hide");
  reply(JOBS);
  await user.click(screen.getByRole("button", { name: "Show again: Acorn" }));
  expect(fetchMock.mock.lastCall?.[0]).toBe("/api/companies/show");
  expect(JSON.parse(fetchMock.mock.lastCall![1]!.body as string)).toEqual({
    name: "Acorn",
  });
  await waitFor(() => expect(screen.queryByText(/Hidden companies/)).toBeNull());
});
