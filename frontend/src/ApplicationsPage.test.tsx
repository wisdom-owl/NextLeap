import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Application, Applications } from "./api";
import { ApplicationsPage } from "./ApplicationsPage";

function job(id: string, change: Partial<Application>): Application {
  return {
    company: "acorn",
    job_id: id,
    company_name: "Acorn",
    title: `Job ${id}`,
    location: "Pune",
    url: "https://example.com",
    status: "applied",
    date: "2026-03-01T12:00:00Z",
    reply: "none",
    ...change,
  };
}

const LIST: Applications = {
  limits: { same_role_days: 60, other_role_days: 30 },
  applications: [job("1", {}), job("2", { status: "unsure", date: "2026-03-02T12:00:00Z" })],
  replies: [],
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

test("shows jobs newest first and lets the user settle an unsure one", async () => {
  const user = userEvent.setup();
  reply(LIST);
  render(<ApplicationsPage visible />);
  await screen.findByRole("heading", { name: "1 applied, 2 in total" });
  expect(screen.getAllByRole("link", { name: /^Job/ }).map((a) => a.textContent)).toEqual([
    "Job 2",
    "Job 1",
  ]);
  reply({ ...LIST, applications: [job("1", {}), job("2", {})] });
  await user.selectOptions(screen.getByLabelText("Status of Job 2 at Acorn"), "Applied");
  await screen.findByRole("heading", { name: "2 applied, 2 in total" });
  expect(fetchMock.mock.calls[1][0]).toBe("/api/applications/acorn/2");
  expect(fetchMock.mock.calls[1][1]!.body).toBe('{"status":"applied"}');
});

test("keeps what the companies replied", async () => {
  const user = userEvent.setup();
  reply(LIST);
  render(<ApplicationsPage visible />);
  await screen.findByText("1 no reply yet");
  expect(screen.queryByLabelText("Reply for Job 2 at Acorn")).toBeNull();
  const counts = { applied: 9, interviews: 4, rejected: 3, no_reply: 2 };
  reply({
    ...LIST,
    applications: [job("1", { reply: "interview" }), job("3", { reply: "rejected" })],
    replies: [{ title: "Type of role", counts: [{ name: "Backend Developer", ...counts }] }],
  });
  await user.selectOptions(screen.getByLabelText("Reply for Job 1 at Acorn"), "Interview");
  await screen.findByText("1 interview, 1 rejected, 0 no reply yet");
  expect(fetchMock.mock.calls[1][0]).toBe("/api/applications/acorn/1/reply");
  expect(fetchMock.mock.calls[1][1]!.body).toBe('{"reply":"interview"}');
  expect(screen.getByRole("row", { name: "Backend Developer 9 4 3 2" })).toBeTruthy();
});

test("saves the days to wait", async () => {
  const user = userEvent.setup();
  reply(LIST);
  render(<ApplicationsPage visible />);
  const days = await screen.findByLabelText("Different role");
  await user.clear(days);
  await user.type(days, "45");
  const limits = { same_role_days: 60, other_role_days: 45 };
  reply({ ...LIST, limits });
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(JSON.parse(fetchMock.mock.calls[1][1]!.body as string)).toEqual(limits);
});

test("loads only when shown, and shows errors", async () => {
  const { rerender } = render(<ApplicationsPage visible={false} />);
  expect(fetchMock).not.toHaveBeenCalled();
  reply({ detail: "The list is damaged." }, 500);
  rerender(<ApplicationsPage visible />);
  expect((await screen.findByRole("alert")).textContent).toBe("The list is damaged.");
});
