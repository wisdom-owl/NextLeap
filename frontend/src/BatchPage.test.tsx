import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Batch, BatchJob, Question, SharedQuestion } from "./api";
import { BatchPage } from "./BatchPage";

function item(company: string, status: BatchJob["status"], reason = ""): BatchJob {
  return {
    job: {
      site: "lever",
      company,
      id: "1",
      company_name: company,
      title: "Engineer",
      location: "Pune",
    },
    url: "https://jobs.example/1",
    status,
    reason,
    warning: "",
    dealbreakers: [],
    problems: [],
  };
}

function shared(label: string, companies: string[], values: string[]): SharedQuestion {
  const question: Question = {
    id: label,
    label,
    description: "",
    required: true,
    kind: "text",
    options: [],
    values,
    status: "ask",
    note: "",
  };
  const places = companies.map((company) => ({
    company,
    job_id: "1",
    question_id: label,
  }));
  return { question, values, places, companies };
}

const BATCH: Batch = {
  items: [
    item("Acorn", "ready"),
    item("Birch", "needs_you"),
    item("Cedar", "failed", "This job isn't open anymore."),
  ],
  reviewing: false,
  ai_from: null,
  outdated: false,
  questions: [shared("Notice", ["Acorn", "Birch"], [])],
  checks: [shared("Skills", ["Acorn"], ["Python"])],
};

const fetchMock = vi.fn<typeof fetch>();
const sent = () =>
  fetchMock.mock.calls
    .filter(([, options]) => options?.method)
    .map(([url, options]) => [options!.method, url, options!.body ?? ""]);

beforeEach(() => vi.stubGlobal("fetch", fetchMock));

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
});

test("says what may rule the user out", async () => {
  const reason = 'Asks "Do you have 5+ years?" Your resume shows 2 years in total.';
  open({ ...BATCH, items: [{ ...item("Acorn", "ready"), dealbreakers: [reason] }] });
  await screen.findByRole("heading", { name: "May rule you out" });
  expect(screen.getByText(reason)).toBeTruthy();
  // It stays the user's choice.
  expect(screen.getByRole("button", { name: "Open now: Engineer at Acorn" })).toBeTruthy();
});

/** Every request returns the batch as it is now. */
function open(batch: Batch) {
  fetchMock.mockImplementation(async () => new Response(JSON.stringify(batch)));
  render(<BatchPage visible />);
  return userEvent.setup();
}

test("saves an answer for every form that asks, then starts", async () => {
  const user = open(BATCH);
  await screen.findByRole("heading", { name: "1 ready, 1 needs you, 0 applied" });
  expect(screen.getByText("For Acorn, Birch")).toBeTruthy();
  await user.type(screen.getByLabelText("Notice"), "60");
  await user.click(screen.getByRole("button", { name: "Start reviewing" }));
  const { places } = BATCH.questions[0];
  expect(sent()).toEqual([
    ["PUT", "/api/batch/answers", JSON.stringify([{ places, values: ["60"] }])],
    ["PUT", "/api/batch/reviewing", '{"reviewing":true}'],
  ]);
});

test("keeps what was typed while the page refreshes", async () => {
  const user = open(BATCH);
  const field = await screen.findByLabelText("Notice");
  await user.type(field, "60");
  const loads = fetchMock.mock.calls.length;
  await vi.waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(loads), {
    timeout: 4000,
  });
  expect(field).toHaveProperty("value", "60");
  await user.click(screen.getByRole("button", { name: "Save answers" }));
  expect(screen.queryByRole("button", { name: "Save answers" })).toBeNull();
});

test("offers what can be done with each job", async () => {
  const user = open(BATCH);
  await user.click(await screen.findByRole("button", { name: "Skip: Engineer at Acorn" }));
  await user.click(screen.getByRole("button", { name: "Open now: Engineer at Birch" }));
  expect(screen.getByText("This job isn't open anymore.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Try failed jobs again" }));
  await user.click(screen.getByRole("button", { name: "Remove: Engineer at Cedar" }));
  expect(sent().map(([method, url]) => `${method} ${url}`)).toEqual([
    "PUT /api/batch/Acorn/1/skip",
    "PUT /api/batch/Birch/1/open",
    "PUT /api/batch/again",
    "DELETE /api/batch/Cedar/1",
  ]);
});

test("says what is happening", async () => {
  const problems = [{ question: "City", reason: "It didn't respond." }];
  const items = [{ ...item("Acorn", "open"), problems }, item("Birch", "waiting")];
  open({ ...BATCH, items, reviewing: true, questions: [], checks: [] });
  await screen.findByText(/The form of Acorn is open.*The next one opens by itself/);
  expect(screen.getByText("City: It didn't respond.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Pause" })).toBeTruthy();
});

test("explains an empty batch", async () => {
  open({ ...BATCH, items: [] });
  await screen.findByText(/No forms yet/);
});
