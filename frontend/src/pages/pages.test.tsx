import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { createHandlers } from "@/mocks/handlers";
import { createDb } from "@/mocks/fixtures";
import { AppShell } from "@/components/AppShell";
import { Overview } from "./Overview";
import { Emails } from "./Emails";
import { EmailDetail } from "./EmailDetail";
import { Evaluation } from "./Evaluation";

const db = createDb(Date.UTC(2026, 11, 2, 12));
const server = setupServer(...createHandlers(db));
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      {
        element: <AppShell />,
        children: [
          { path: "/", element: <Overview /> },
          { path: "/emails", element: <Emails /> },
          { path: "/emails/:id", element: <EmailDetail /> },
          { path: "/evaluation", element: <Evaluation /> },
        ],
      },
    ],
    { initialEntries: [path] },
  );
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const idOf = (kind: string) => db.rows.find((r) => r.kind === kind)!.summary.id;

describe("pages (MSW)", () => {
  it("overview shows counts, the agent-finding tag and 'not yet run' for the model", async () => {
    renderAt("/");
    const total = await screen.findByTestId("stat-total");
    expect(within(total).getByText("MOCK")).toBeInTheDocument();
    expect(
      within(await screen.findByTestId("stat-phishing")).getByText("Agent finding"),
    ).toBeInTheDocument();
    expect(await screen.findByTestId("no-test-report")).toHaveTextContent(
      "Final evaluation not yet run",
    );
    expect(await screen.findByTestId("failure-callout")).toBeInTheDocument();
  });

  it("email list filters through the URL", async () => {
    renderAt("/emails?status=agent_failed");
    const table = await screen.findByTestId("email-table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.length).toBeGreaterThan(0);
    for (const r of rows) expect(within(r).getByText("Agent failed")).toBeInTheDocument();
  });

  it("investigation page renders body as text, highlights evidence and defangs URLs", async () => {
    renderAt(`/emails/${idOf("credential")}`);
    const body = await screen.findByTestId("email-body");
    expect(body.querySelectorAll("mark").length).toBeGreaterThan(0);
    expect(body.querySelector("a")).toBeNull();
    expect(screen.getByTestId("url-list")).toHaveTextContent(
      "hxxp://mail-quota[.]example/verify-login",
    );
    expect(screen.getByTestId("evidence-list")).toBeInTheDocument();
  });

  it.each([
    ["failed", "The agents could not finish"],
    ["routed_out", "No investigation needed"],
    ["investigating", "Agents running…"],
    ["received", "Waiting for the model"],
  ])("agent panel state for %s", async (kind, text) => {
    renderAt(`/emails/${idOf(kind)}`);
    expect(await screen.findByTestId("agent-panel")).toHaveTextContent(text);
  });

  it("shows an error with the request id", async () => {
    server.use(
      http.get("*/api/v1/emails/:id", () =>
        HttpResponse.json(
          {
            error: {
              code: "not_found",
              message: "Email not found",
              request_id: "req-123",
              details: [],
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderAt("/emails/00000000-0000-4000-8000-ffffffffffff");
    expect(await screen.findByText(/request req-123/)).toBeInTheDocument();
  });

  it("evaluation shows 'not yet available' for null sections", async () => {
    renderAt("/evaluation");
    expect(
      within(await screen.findByTestId("eval-test_report")).getByText("Not yet available"),
    ).toBeInTheDocument();
  });
});
