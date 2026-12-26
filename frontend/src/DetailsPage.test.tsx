import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { DetailGroup } from "./api";
import { DetailsPage } from "./DetailsPage";

const GROUPS: DetailGroup[] = [
  { title: "Contact", details: [{ label: "Email", text: "asha@example.com", note: "" }] },
  {
    title: "Engineer at Acme",
    details: [{ label: "What you did", text: "Built APIs.\nCut costs.", note: "" }],
  },
  {
    title: "Your saved answers",
    details: [{ label: "Monthly pay?", text: "1 lakh", note: "Saved before." }],
  },
];

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => vi.stubGlobal("fetch", fetchMock));

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
});

function reply(body: unknown, status = 200) {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(body), { status }));
}

function open() {
  reply(GROUPS);
  const user = userEvent.setup();
  render(<DetailsPage />);
  return user;
}

test("copies a detail with its line breaks", async () => {
  const user = open();
  await user.click(
    await screen.findByRole("button", { name: "Copy What you did, Engineer at Acme" }),
  );
  expect(await navigator.clipboard.readText()).toBe("Built APIs.\nCut costs.");
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(screen.getByText("Saved before.")).toBeTruthy();
});

test("finds a detail by any of its words", async () => {
  const user = open();
  await screen.findByText("asha@example.com");
  await user.type(screen.getByLabelText("Find a detail"), "acme did");
  expect(screen.getByText("What you did")).toBeTruthy();
  expect(screen.queryByText("Email")).toBeNull();
  await user.type(screen.getByLabelText("Find a detail"), " zebra");
  expect(screen.getByText("Nothing found.")).toBeTruthy();
});

test("is up to date when the user comes back to it", async () => {
  open();
  await screen.findByText("asha@example.com");
  reply([{ title: "Contact", details: [{ label: "Email", text: "new@example.com", note: "" }] }]);
  window.dispatchEvent(new Event("focus"));
  expect(await screen.findByText("new@example.com")).toBeTruthy();
});

test("says why the details can't be shown", async () => {
  reply({ detail: "Upload a resume first." }, 404);
  render(<DetailsPage />);
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toBe("Upload a resume first."),
  );
});
