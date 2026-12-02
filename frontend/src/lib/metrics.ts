/**
 * Reading ML metric files served by GET /metrics. Their JSON shape is owned by ML (ML.md §6–7) and
 * not fixed in the API schema yet, so values are read defensively: a missing or non-numeric value
 * is `null` and the UI shows "—", never a made-up number.
 */
export function readNumber(
  obj: Record<string, unknown> | null | undefined,
  ...path: string[]
): number | null {
  let cur: unknown = obj;
  for (const key of path) {
    if (typeof cur !== "object" || cur === null) return null;
    cur = (cur as Record<string, unknown>)[key];
  }
  return typeof cur === "number" && Number.isFinite(cur) ? cur : null;
}

export type Headline = { key: string; label: string; value: number | null };

/** Headline test metrics (DASHBOARD.md §3.1). Tries common key spellings. */
export function headlineMetrics(
  testReport: Record<string, unknown> | null | undefined,
): Headline[] {
  const pick = (...keys: string[]) => {
    for (const k of keys) {
      const v = readNumber(testReport, k);
      if (v !== null) return v;
    }
    return null;
  };
  return [
    { key: "macro_f1", label: "Macro-F1", value: pick("macro_f1", "f1_macro") },
    { key: "spam_recall", label: "Spam recall", value: pick("spam_recall", "recall_spam") },
    { key: "fpr", label: "FPR", value: pick("fpr", "false_positive_rate") },
    { key: "fnr", label: "FNR", value: pick("fnr", "false_negative_rate") },
  ];
}

/** Flatten one level of a metrics object into rows for a generic table. */
export function flatRows(obj: Record<string, unknown>): { key: string; value: string }[] {
  return Object.entries(obj)
    .filter(([k]) => k !== "is_placeholder")
    .map(([key, v]) => ({
      key,
      value:
        typeof v === "number"
          ? Number.isInteger(v)
            ? String(v)
            : v.toFixed(4)
          : typeof v === "string" || typeof v === "boolean"
            ? String(v)
            : Array.isArray(v)
              ? `${v.length} items`
              : v === null
                ? "—"
                : "object",
    }));
}
