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

export type Cell = "phishing" | "spam" | "legitimate" | "pending";
/** One cell per email (newest first) for the overview grid. */
export function cellsFor(emails: EmailSummary[], max: number): Cell[] {
  return emails
    .slice(0, max)
    .map((e) =>
      e.likely_phishing
        ? "phishing"
        : e.label === "spam"
          ? "spam"
          : e.label === "legitimate"
            ? "legitimate"
            : "pending",
    );
}
