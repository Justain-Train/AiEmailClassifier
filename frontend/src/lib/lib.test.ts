import { describe, expect, it } from "vitest";
import type { EmailDetail, EmailSummary, Evidence } from "@/api/types";
import { defang } from "./defang";
import { highlightEvidence } from "./highlight";
import { DEFAULT_FILTERS, filtersFromSearch, filtersToQuery, filtersToSearch } from "./filters";
import { bucketize, cellsFor, share } from "./activity";
import { formatInt, formatMs, formatPct, formatUsd, parseSender, relativeTime } from "./format";
import { isPlaceholder, overviewNumbers } from "./overview";
import { flatRows, headlineMetrics, readNumber } from "./metrics";
import { isNavActive } from "./nav";
import { agentView } from "./routing";
import { isRunning, statusTone } from "./status";

const ev = (id: string, quote: string, location: Evidence["location"] = "body"): Evidence => ({
  id,
  quote,
  location,
  tactic: "urgency",
  rationale: "r",
});

describe("defang", () => {
  it("neutralises scheme and dots", () => {
    expect(defang("https://evil.example.com/login")).toBe("hxxps://evil[.]example[.]com/login");
    expect(defang("http://a.b")).toBe("hxxp://a[.]b");
    expect(defang("www.x.org")).toBe("www[.]x[.]org");
  });
});

describe("highlightEvidence", () => {
  it("returns one plain segment when nothing matches", () => {
    expect(highlightEvidence("hello", [ev("e1", "absent")])).toEqual([
      { text: "hello", evidenceIds: [] },
    ]);
  });
  it("marks every occurrence of a repeated quote", () => {
    const segs = highlightEvidence("act now, act now", [ev("e1", "act now")]);
    expect(segs.filter((s) => s.evidenceIds.includes("e1")).map((s) => s.text)).toEqual([
      "act now",
      "act now",
    ]);
    expect(segs.map((s) => s.text).join("")).toBe("act now, act now");
  });
  it("merges overlapping quotes and keeps both ids", () => {
    const segs = highlightEvidence("verify your password now", [
      ev("a", "verify your password"),
      ev("b", "password now"),
    ]);
    expect(segs).toEqual([
      { text: "verify your ", evidenceIds: ["a"] },
      { text: "password", evidenceIds: ["a", "b"] },
      { text: " now", evidenceIds: ["b"] },
    ]);
  });
  it("is case-sensitive, ignores non-body evidence and treats regex characters literally", () => {
    expect(
      highlightEvidence("Pay $5 (now)", [
        ev("a", "$5 (now)"),
        ev("b", "pay"),
        ev("c", "Pay", "subject"),
      ]),
    ).toEqual([
      { text: "Pay ", evidenceIds: [] },
      { text: "$5 (now)", evidenceIds: ["a"] },
    ]);
  });
  it("lets whitespace in a quote match line breaks in the body", () => {
    const segs = highlightEvidence("click\n  here", [ev("a", "click here")]);
    expect(segs).toEqual([{ text: "click\n  here", evidenceIds: ["a"] }]);
  });
  it("never produces HTML: text is passed through untouched", () => {
    const body = "<script>alert(1)</script>";
    expect(
      highlightEvidence(body, [ev("a", "<script>")])
        .map((s) => s.text)
        .join(""),
    ).toBe(body);
  });
});

describe("filters", () => {
  it("round-trips through the query string", () => {
    const f = {
      ...DEFAULT_FILTERS,
      label: "spam" as const,
      risk: "high" as const,
      phishing: true,
      status: "agent_failed" as const,
      q: "invoice",
      range: "7d" as const,
      sort: "confidence" as const,
      page: 3,
      pageSize: 50,
    };
    expect(filtersFromSearch(filtersToSearch(f))).toEqual(f);
  });
  it("omits defaults and rejects junk", () => {
    expect(filtersToSearch(DEFAULT_FILTERS).toString()).toBe("");
    expect(
      filtersFromSearch(new URLSearchParams("label=evil&page=-2&size=9999&sort=x&phishing=maybe")),
    ).toEqual({ ...DEFAULT_FILTERS, pageSize: 100 });
  });
  it("maps the range to an ISO `from`", () => {
    const now = Date.UTC(2026, 11, 2, 12);
    expect(filtersToQuery({ ...DEFAULT_FILTERS, range: "24h" }, now).from).toBe(
      "2026-12-01T12:00:00.000Z",
    );
    expect(filtersToQuery(DEFAULT_FILTERS, now).from).toBeNull();
    expect(filtersToQuery({ ...DEFAULT_FILTERS, phishing: false }, now).likely_phishing).toBe(
      false,
    );
  });
});

const summary = (over: Partial<EmailSummary>): EmailSummary => ({
  id: "x",
  created_at: "2026-12-02T11:30:00Z",
  sender: null,
  subject: "s",
  label: "spam",
  confidence: 0.9,
  risk_level: null,
  likely_phishing: null,
  status: "classified",
  ...over,
});

describe("activity", () => {
  const now = Date.UTC(2026, 11, 2, 12, 10);
  it("buckets by label into the right hour and drops out-of-range emails", () => {
    const b = bucketize(
      [
        summary({}),
        summary({ label: "legitimate" }),
        summary({ label: null }),
        summary({ likely_phishing: true, created_at: "2026-12-02T12:05:00Z" }),
        summary({ created_at: "2026-11-01T00:00:00Z" }),
      ],
      { count: 3, sizeMs: 3600_000 },
      now,
    );
    expect(b.map((x) => [x.legitimate, x.spam, x.pending, x.phishing])).toEqual([
      [0, 0, 0, 0],
      [1, 1, 1, 0],
      [0, 1, 0, 1],
    ]);
  });
  it("share is null for an empty total", () => {
    expect(share(1, 0)).toBeNull();
    expect(share(1, 4)).toBe(0.25);
  });
  it("cells mark phishing first", () => {
    expect(
      cellsFor(
        [
          summary({ likely_phishing: true }),
          summary({ label: "legitimate" }),
          summary({ label: null }),
        ],
        2,
      ),
    ).toEqual(["phishing", "legitimate"]);
  });
});

describe("format", () => {
  it("formats numbers honestly", () => {
    expect(formatPct(null)).toBe("—");
    expect(formatPct(0.256)).toBe("25.6%");
    expect(formatPct(42, { isPercent: true, digits: 0 })).toBe("42%");
    expect(formatInt(1234)).toBe("1,234");
    expect(formatMs(850)).toBe("850 ms");
    expect(formatMs(3450)).toBe("3.5 s");
    expect(formatUsd(0)).toBe("$0");
  });
  it("relative time", () => {
    const now = Date.parse("2026-12-02T12:00:00Z");
    expect(relativeTime("2026-12-02T11:59:58Z", now)).toBe("just now");
    expect(relativeTime("2026-12-02T11:30:00Z", now)).toBe("30m ago");
    expect(relativeTime("2026-11-30T12:00:00Z", now)).toBe("2d ago");
  });
  it("parses senders", () => {
    expect(parseSender('"Bank X" <a@b.example>')).toEqual({
      name: "Bank X",
      address: "a@b.example",
    });
    expect(parseSender("a@b.example")).toEqual({ name: null, address: "a@b.example" });
    expect(parseSender(null)).toEqual({ name: null, address: null });
  });
});

describe("overview + metrics", () => {
  it("derives headline numbers from /stats", () => {
    const n = overviewNumbers({
      total: 10,
      by_label: { legitimate: 6, spam: 3 },
      by_risk: {},
      by_status: { received: 1, agent_failed: 2, investigating: 1 },
      likely_phishing_count: 2,
      routed_to_agents_pct: 40,
      agent_failure_pct: 5,
      avg_ml_latency_ms: 3,
      avg_agent_latency_ms: null,
      total_llm_cost_usd: 0,
      recent_suspicious: [],
    });
    expect(n).toMatchObject({
      classified: 9,
      legitimate: 6,
      spam: 3,
      pending: 1,
      needsRetry: 2,
      running: 1,
      phishing: 2,
    });
    expect(n.spamShare).toBeCloseTo(1 / 3);
  });
  it("detects placeholder data", () => {
    expect(isPlaceholder({ is_placeholder: true })).toBe(true);
    expect(isPlaceholder({})).toBe(false);
    expect(isPlaceholder(null)).toBe(false);
  });
  it("reads metrics defensively and never invents numbers", () => {
    expect(readNumber({ a: { b: 0.5 } }, "a", "b")).toBe(0.5);
    expect(readNumber({ a: "0.5" }, "a")).toBeNull();
    expect(headlineMetrics(null).every((m) => m.value === null)).toBe(true);
    expect(headlineMetrics({ macro_f1: 0.97 })[0]?.value).toBe(0.97);
    expect(flatRows({ a: 1, b: 0.12345, is_placeholder: true, c: [1, 2] })).toEqual([
      { key: "a", value: "1" },
      { key: "b", value: "0.1235" },
      { key: "c", value: "2 items" },
    ]);
  });
});

describe("nav + routing + status", () => {
  it("matches sidebar links by path and their own query", () => {
    expect(isNavActive("/emails", "/emails", "")).toBe(true);
    expect(isNavActive("/emails", "/emails", "?phishing=yes")).toBe(false);
    expect(isNavActive("/emails?phishing=yes", "/emails", "?phishing=yes&page=2")).toBe(true);
    expect(isNavActive("/", "/emails", "")).toBe(false);
  });
  it("chooses the agent panel state", () => {
    const base = {
      status: "classified",
      investigation: { result: null, meta: null },
      routing: { run_agents: false, reason: "high_confidence_legitimate", threshold: 0.95 },
    } as unknown as EmailDetail;
    expect(agentView(base)).toBe("routed_out");
    expect(agentView({ ...base, status: "investigating" })).toBe("running");
    expect(agentView({ ...base, status: "agent_failed" })).toBe("failed");
    expect(agentView({ ...base, status: "received" })).toBe("not_classified");
    expect(agentView({ ...base, routing: null })).toBe("not_run");
  });
  it("status helpers", () => {
    expect(isRunning("explaining")).toBe(true);
    expect(isRunning("completed")).toBe(false);
    expect(statusTone("agent_failed")).toBe("danger");
  });
});
