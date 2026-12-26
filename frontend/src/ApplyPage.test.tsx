import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { PreparedForm, Question } from "./api";
import { ApplyPage } from "./ApplyPage";

function question(id: string, change: Partial<Question>): Question {
  return {
    id,
    label: id,
    description: "",
    required: true,
    kind: "text",
    options: [],
    values: [],
    status: "ask",
    note: "",
    ...change,
  };
}

const FORM: PreparedForm = {
  job: { site: "greenhouse", company: "acorn", id: "42", company_name: "Acorn", title: "Engineer", location: "Pune" },
  url: "https://example.com/form",
  questions: [
    question("Email", { status: "ready", values: ["asha@example.com"] }),
    question("Resume", { status: "ready", kind: "file", values: ["Your resume"] }),
    question("Variable pay", { description: "In lakhs" }),
    question("Shift", { kind: "choice", options: ["Day", "Night"] }),
    question("Tools", {
      kind: "choices",
      options: ["Git", "Jira", "Figma"],
      values: ["Git"],
      status: "check",
      note: "Written from your resume.",
    }),
    question("Privacy policy", { status: "form", kind: "choice", options: ["Agree"] }),
    question("Website", { status: "optional", required: false }),
  ],
  warning: "",
  dealbreakers: [],
};

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => vi.stubGlobal("fetch", fetchMock));

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
});

function reply(body: unknown, status = 200) {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(body), { status }));
}

async function openForm(form = FORM) {
  const user = userEvent.setup();
  render(<ApplyPage />);
  reply(form);
  await user.type(screen.getByLabelText("Job link"), "https://example.com/?gh_jid=42");
  await user.click(screen.getByRole("button", { name: "Read form" }));
  await screen.findByRole("heading", { name: "Engineer" });
  return user;
}

test("shows what differs on an Ashby form", async () => {
  await openForm({
    ...FORM,
    job: { ...FORM.job, site: "ashby" },
    questions: [
      question("Notice", { kind: "number" }),
      question("Start", { kind: "date" }),
      question("Rate your SQL", { kind: "other", status: "form" }),
    ],
  });
  expect(screen.getByLabelText("Notice")).toHaveProperty("type", "number");
  expect(screen.getByLabelText("Start")).toHaveProperty("type", "date");
  const others = screen.getByRole("heading", { name: "Answer on the form (1)" });
  expect(within(others.parentElement!).getByText("Rate your SQL")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /^Accept on the form/ })).toBeNull();
  expect(screen.getByText(/sends each answer to Ashby/)).toBeTruthy();
});

test("sorts the questions by who answers them", async () => {
  await openForm();
  expect(screen.getByRole("heading", { name: "Needs you (2)" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Please check (1)" })).toBeTruthy();
  const agreements = screen.getByRole("heading", { name: "Accept on the form (1)" });
  expect(within(agreements.parentElement!).getByText("Privacy policy")).toBeTruthy();
  expect(screen.getByText("2 questions still need you.")).toBeTruthy();
  expect(screen.getByLabelText("Variable pay")).toHaveProperty("value", "");
  expect(screen.getByText("Written from your resume.")).toBeTruthy();
});

test("sends the answers, without files and agreements", async () => {
  const user = await openForm();
  await user.type(screen.getByLabelText("Variable pay"), "2");
  await user.selectOptions(screen.getByLabelText("Shift"), "Day");
  await user.click(screen.getByLabelText("Jira"));
  await user.click(screen.getByLabelText("Git"));
  expect(screen.getByText("Everything NextLeap can fill is answered.")).toBeTruthy();

  reply({ filled: 5, problems: [{ question: "Shift", reason: "It didn't respond." }] });
  await user.click(screen.getByRole("button", { name: "Fill form" }));
  await screen.findByText(/5 answers filled/);
  expect(screen.getByText("Shift: It didn't respond.")).toBeTruthy();
  const [url, options] = fetchMock.mock.calls[1];
  expect(url).toBe("/api/applications/fill");
  expect(JSON.parse(options!.body as string)).toEqual({
    site: "greenhouse",
    company: "acorn",
    job_id: "42",
    anyway: false,
    answers: {
      Email: ["asha@example.com"],
      "Variable pay": ["2"],
      Shift: ["Day"],
      Tools: ["Jira"],
      Website: [],
    },
  });
});

test("offers answers to copy if the form refuses them", async () => {
  const user = await openForm();
  reply({ filled: 1, problems: [] });
  await user.click(screen.getByRole("button", { name: "Fill form" }));
  await user.click(await screen.findByText("If the form doesn't accept your submission"));
  await user.click(screen.getByRole("button", { name: "Copy Email" }));
  expect(await screen.findByRole("button", { name: "Copy Email" })).toHaveProperty(
    "textContent",
    "Copied",
  );
  expect(await navigator.clipboard.readText()).toBe("asha@example.com");
});

test("shows errors and keeps what was typed", async () => {
  const user = await openForm();
  await user.type(screen.getByLabelText("Variable pay"), "2");
  reply({ detail: "Microsoft Edge wasn't found." }, 422);
  await user.click(screen.getByRole("button", { name: "Fill form" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Microsoft Edge wasn't found.");
  expect(screen.getByLabelText("Variable pay")).toHaveProperty("value", "2");
});

test("asks before applying to a company again early", async () => {
  const user = userEvent.setup();
  render(<ApplyPage />);
  await user.type(screen.getByLabelText("Job link"), "x");
  reply({ detail: "You applied on 1 Mar.", can_continue: true }, 409);
  await user.click(screen.getByRole("button", { name: "Read form" }));
  await screen.findByText("You applied on 1 Mar.");
  reply(FORM);
  await user.click(screen.getByRole("button", { name: "Continue anyway" }));
  await screen.findByRole("heading", { name: "Engineer" });
  expect(JSON.parse(fetchMock.mock.calls[1][1]!.body as string).anyway).toBe(true);
  // Filling keeps the decision.
  reply({ filled: 1, problems: [] });
  await user.click(screen.getByRole("button", { name: "Fill form" }));
  expect(JSON.parse(fetchMock.mock.calls[2][1]!.body as string).anyway).toBe(true);
});

test("does not offer to repeat the same job", async () => {
  const user = userEvent.setup();
  render(<ApplyPage />);
  await user.type(screen.getByLabelText("Job link"), "x");
  reply({ detail: "You already applied.", can_continue: false }, 409);
  await user.click(screen.getByRole("button", { name: "Read form" }));
  await screen.findByText("You already applied.");
  expect(screen.queryByRole("button", { name: "Continue anyway" })).toBeNull();
});

test("reads a job chosen on the Jobs page at once", async () => {
  reply(FORM);
  render(<ApplyPage startWith="https://example.com/jobs/42" />);
  await screen.findByRole("heading", { name: "Engineer" });
  expect(JSON.parse(fetchMock.mock.calls[0][1]!.body as string).link).toBe(
    "https://example.com/jobs/42",
  );
});
