import type { EmailSummary } from "@/api/types";
import type { Range } from "./filters";

export type Bucket = {
  start: number;
  legitimate: number;
  spam: number;
  phishing: number;
  pending: number;
};
export type BucketSpec = { count: number; sizeMs: number };

const HOUR = 3600_000;
export const RANGE_BUCKETS: Record<Range, BucketSpec> = {
  "24h": { count: 24, sizeMs: HOUR },
  "7d": { count: 28, sizeMs: 6 * HOUR },
  "30d": { count: 30, sizeMs: 24 * HOUR },
  all: { count: 30, sizeMs: 24 * HOUR },
};

/**
 * Count emails per time bucket by ML label, ending at the current bucket. Uses only the emails it
 * is given (the latest page of GET /emails), because the API has no time-series endpoint; the
 * chart states how many emails it is based on.
 */
export function bucketize(
  emails: EmailSummary[],
  spec: BucketSpec,
  now: number = Date.now(),
): Bucket[] {
  const end = Math.floor(now / spec.sizeMs) * spec.sizeMs + spec.sizeMs;
  const start = end - spec.count * spec.sizeMs;
  const buckets: Bucket[] = Array.from({ length: spec.count }, (_, i) => ({
    start: start + i * spec.sizeMs,
    legitimate: 0,
    spam: 0,
    phishing: 0,
    pending: 0,
  }));
  for (const e of emails) {
    const t = new Date(e.created_at).getTime();
    if (t < start || t >= end) continue;
    const b = buckets[Math.floor((t - start) / spec.sizeMs)];
    if (!b) continue;
    if (e.label === "spam") b.spam += 1;
    else if (e.label === "legitimate") b.legitimate += 1;
    else b.pending += 1;
    if (e.likely_phishing) b.phishing += 1;
  }
  return buckets;
}

export function bucketTotal(b: Bucket): number {
  return b.legitimate + b.spam + b.pending;
}

export function share(part: number, total: number): number | null {
  return total > 0 ? part / total : null;
}

/**
 * ML confidence tier of one email. "Low confidence" = the model's probability for its own label is
 * below the routing threshold T_legit (from the served model). A low-confidence legitimate email is
 * exactly what the router sends to the agents as `low_confidence`; spam is always routed, and its
 * tier only shows how sure the model was. Without a threshold every label counts as confident.
 */
export type Tier = "spam" | "spam_low" | "legit_low" | "legitimate" | "pending";
export const TIERS: Tier[] = ["spam", "spam_low", "legit_low", "legitimate", "pending"];

export function tierOf(e: EmailSummary, threshold: number | null | undefined): Tier {
  if (e.label === null) return "pending";
  const low = threshold != null && e.confidence !== null && e.confidence < threshold;
  if (e.label === "spam") return low ? "spam_low" : "spam";
  return low ? "legit_low" : "legitimate";
}

export type ShareCell = { id: string; tier: Tier; phishing: boolean; confidence: number | null };

/** One cell per email (newest first) for the overview grid; `phishing` is the agents' finding. */
export function shareCells(
  emails: EmailSummary[],
  max: number,
  threshold: number | null | undefined,
): ShareCell[] {
  return emails.slice(0, max).map((e) => ({
    id: e.id,
    tier: tierOf(e, threshold),
    phishing: e.likely_phishing === true,
    confidence: e.confidence,
  }));
}

export function tierCounts(cells: ShareCell[]): Record<Tier, number> {
  const out = Object.fromEntries(TIERS.map((t) => [t, 0])) as Record<Tier, number>;
  for (const c of cells) out[c.tier] += 1;
  return out;
}
