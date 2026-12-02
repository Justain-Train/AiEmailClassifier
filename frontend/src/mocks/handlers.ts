import { http, HttpResponse } from "msw";
import type { DashboardStats, EmailPage, EmailStatus, Label, RiskLevel } from "@/api/types";
import {
  buildDetail,
  createDb,
  MOCK_METRICS,
  MOCK_MODEL,
  MOCK_MODEL_VERSION,
  type MockDb,
} from "./fixtures";

const API = "*/api/v1";

function notFound(id: string) {
  return HttpResponse.json(
    {
      error: {
        code: "not_found",
        message: `Email ${id} not found`,
        request_id: "mock-req",
        details: [],
      },
    },
    { status: 404 },
  );
}

export function createHandlers(db: MockDb = createDb()) {
  return [
    http.get(`${API}/health`, () =>
      HttpResponse.json({
        status: "ok",
        database: true,
        model_loaded: true,
        model_version: MOCK_MODEL_VERSION,
      }),
    ),
    http.get(`${API}/models/current`, () => HttpResponse.json(MOCK_MODEL)),
    http.get(`${API}/metrics`, () => HttpResponse.json({ ...MOCK_METRICS, is_placeholder: true })),
    http.get(`${API}/stats`, () => {
      const items = db.rows.map((r) => r.summary);
      const count = <K extends string>(f: (s: (typeof items)[number]) => K | null) => {
        const out: Partial<Record<K, number>> = {};
        for (const s of items) {
          const k = f(s);
          if (k !== null) out[k] = (out[k] ?? 0) + 1;
        }
        return out;
      };
      const classified = items.filter((s) => s.status !== "received").length;
      const routed = db.rows.filter(
        (r) => r.summary.status !== "received" && r.kind !== "routed_out",
      ).length;
      const failed = items.filter((s) => s.status === "agent_failed").length;
      const stats: DashboardStats & { is_placeholder: true } = {
        is_placeholder: true,
        total: items.length,
        by_label: count<Label>((s) => s.label),
        by_risk: count<RiskLevel>((s) => s.risk_level),
        by_status: count<EmailStatus>((s) => s.status),
        likely_phishing_count: items.filter((s) => s.likely_phishing).length,
        routed_to_agents_pct: classified ? (routed / classified) * 100 : 0,
        agent_failure_pct: routed ? (failed / routed) * 100 : 0,
        avg_ml_latency_ms: 4.2,
        avg_agent_latency_ms: 3450,
        total_llm_cost_usd: 0,
        recent_suspicious: items
          .filter((s) => s.risk_level === "high" || s.likely_phishing)
          .slice(0, 6),
      };
      return HttpResponse.json(stats);
    }),
    http.get(`${API}/emails`, ({ request }) => {
      const p = new URL(request.url).searchParams;
      let items = db.rows.map((r) => r.summary);
      const label = p.get("label");
      const risk = p.get("risk_level");
      const phishing = p.get("likely_phishing");
      const status = p.get("status");
      const q = p.get("q")?.toLowerCase();
      const from = p.get("from");
      if (label) items = items.filter((s) => s.label === label);
      if (risk) items = items.filter((s) => s.risk_level === risk);
      if (phishing)
        items = items.filter((s) => Boolean(s.likely_phishing) === (phishing === "true"));
      if (status) items = items.filter((s) => s.status === status);
      if (q)
        items = items.filter((s) => `${s.sender ?? ""} ${s.subject}`.toLowerCase().includes(q));
      if (from) items = items.filter((s) => s.created_at >= from);
      const sort = p.get("sort") ?? "-created_at";
      const desc = sort.startsWith("-");
      const key = sort.replace(/^-/, "");
      items = [...items].sort((a, b) => {
        const av = key === "confidence" ? (a.confidence ?? -1) : a.created_at;
        const bv = key === "confidence" ? (b.confidence ?? -1) : b.created_at;
        return (av < bv ? -1 : av > bv ? 1 : 0) * (desc ? -1 : 1);
      });
      const page = Number(p.get("page") ?? 1);
      const size = Number(p.get("page_size") ?? 20);
      const body: EmailPage = {
        items: items.slice((page - 1) * size, page * size),
        page,
        page_size: size,
        total: items.length,
      };
      return HttpResponse.json(body);
    }),
    http.get(`${API}/emails/:id`, ({ params }) => {
      const row = db.rows.find((r) => r.summary.id === params.id);
      return row ? HttpResponse.json(buildDetail(row)) : notFound(String(params.id));
    }),
    http.post(`${API}/emails/:id/investigate`, ({ params }) => {
      const row = db.rows.find((r) => r.summary.id === params.id);
      if (!row) return notFound(String(params.id));
      // Simulate a run: investigating now, then the template's final state a few seconds later.
      const finalKind =
        row.kind === "failed" || row.kind === "routed_out" ? "lowconf_legit" : row.kind;
      row.summary = {
        ...row.summary,
        status: "investigating",
        risk_level: null,
        likely_phishing: null,
      };
      const original = { ...row };
      setTimeout(() => {
        row.kind = finalKind;
        row.summary = {
          ...original.summary,
          status: "completed",
          risk_level: "low",
          likely_phishing: false,
        };
        if (finalKind === "credential" || finalKind === "invoice")
          row.summary = { ...row.summary, risk_level: "high", likely_phishing: true };
      }, 4000);
      return HttpResponse.json(buildDetail(row), { status: 202 });
    }),
  ];
}
