import type { EmailListQuery, EmailStatus, Label, RiskLevel } from "@/api/types";

export type Range = "24h" | "7d" | "30d" | "all";
export type Filters = {
  label: Label | null;
  risk: RiskLevel | null;
  phishing: boolean | null;
  status: EmailStatus | null;
  q: string;
  range: Range;
  sort: NonNullable<EmailListQuery["sort"]>;
  page: number;
  pageSize: number;
};

export const DEFAULT_FILTERS: Filters = {
  label: null,
  risk: null,
  phishing: null,
  status: null,
  q: "",
  range: "all",
  sort: "-created_at",
  page: 1,
  pageSize: 20,
};

const LABELS = ["legitimate", "spam"] as const;
const RISKS = ["low", "medium", "high"] as const;
const STATUSES = [
  "received",
  "classified",
  "investigating",
  "explaining",
  "completed",
  "agent_failed",
] as const;
const SORTS = ["created_at", "-created_at", "confidence", "-confidence"] as const;
const RANGES = ["24h", "7d", "30d", "all"] as const;

function pick<T extends string>(value: string | null, allowed: readonly T[]): T | null {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : null;
}
function positiveInt(value: string | null, fallback: number): number {
  const n = Number(value);
  return Number.isInteger(n) && n > 0 ? n : fallback;
}

/** URL query string → filters. Unknown or invalid values fall back to defaults. */
export function filtersFromSearch(search: URLSearchParams): Filters {
  const phishing = search.get("phishing");
  return {
    label: pick(search.get("label"), LABELS),
    risk: pick(search.get("risk"), RISKS),
    phishing: phishing === "yes" ? true : phishing === "no" ? false : null,
    status: pick(search.get("status"), STATUSES),
    q: (search.get("q") ?? "").slice(0, 200),
    range: pick(search.get("range"), RANGES) ?? DEFAULT_FILTERS.range,
    sort: pick(search.get("sort"), SORTS) ?? DEFAULT_FILTERS.sort,
    page: positiveInt(search.get("page"), 1),
    pageSize: Math.min(positiveInt(search.get("size"), DEFAULT_FILTERS.pageSize), 100),
  };
}

/** Filters → URL query string; defaults are omitted so URLs stay short. */
export function filtersToSearch(f: Filters): URLSearchParams {
  const s = new URLSearchParams();
  if (f.label) s.set("label", f.label);
  if (f.risk) s.set("risk", f.risk);
  if (f.phishing !== null) s.set("phishing", f.phishing ? "yes" : "no");
  if (f.status) s.set("status", f.status);
  if (f.q) s.set("q", f.q);
  if (f.range !== DEFAULT_FILTERS.range) s.set("range", f.range);
  if (f.sort !== DEFAULT_FILTERS.sort) s.set("sort", f.sort);
  if (f.page !== 1) s.set("page", String(f.page));
  if (f.pageSize !== DEFAULT_FILTERS.pageSize) s.set("size", String(f.pageSize));
  return s;
}

const RANGE_MS: Record<Exclude<Range, "all">, number> = {
  "24h": 24 * 3600_000,
  "7d": 7 * 24 * 3600_000,
  "30d": 30 * 24 * 3600_000,
};

/** Filters → API query (GET /emails). */
export function filtersToQuery(f: Filters, now: number = Date.now()): EmailListQuery {
  return {
    label: f.label,
    risk_level: f.risk,
    likely_phishing: f.phishing,
    status: f.status,
    q: f.q || null,
    from: f.range === "all" ? null : new Date(now - RANGE_MS[f.range]).toISOString(),
    sort: f.sort,
    page: f.page,
    page_size: f.pageSize,
  };
}
