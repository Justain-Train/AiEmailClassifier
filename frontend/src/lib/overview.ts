import type { DashboardStats } from "@/api/types";
import { share } from "./activity";

export type OverviewNumbers = {
  total: number;
  classified: number;
  legitimate: number;
  spam: number;
  phishing: number;
  pending: number;
  legitimateShare: number | null;
  spamShare: number | null;
  needsRetry: number;
  running: number;
};

/** Headline numbers for the overview, all derived from GET /stats. */
export function overviewNumbers(s: DashboardStats): OverviewNumbers {
  const legitimate = s.by_label.legitimate ?? 0;
  const spam = s.by_label.spam ?? 0;
  const classified = legitimate + spam;
  return {
    total: s.total,
    classified,
    legitimate,
    spam,
    phishing: s.likely_phishing_count,
    pending: s.by_status.received ?? 0,
    legitimateShare: share(legitimate, classified),
    spamShare: share(spam, classified),
    needsRetry: s.by_status.agent_failed ?? 0,
    running: (s.by_status.investigating ?? 0) + (s.by_status.explaining ?? 0),
  };
}

/** Whether a response was served by the mock API (fixtures carry `is_placeholder: true`). */
export function isPlaceholder(data: unknown): boolean {
  return (
    typeof data === "object" &&
    data !== null &&
    (data as { is_placeholder?: unknown }).is_placeholder === true
  );
}
