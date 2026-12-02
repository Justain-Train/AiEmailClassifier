/**
 * Model comparison rows from `/metrics.model_comparison` (ARCHITECTURE.md §4.5, ML.md §7.1).
 *
 * The file's shape is owned by ML and not typed in the API schema, so every value is read with
 * `readNumber`: anything missing is `null` and the UI shows "—", never an invented number.
 * "Held out" values come from ML-5's `held_out.pooled.unseen`: each email scored by a model that
 * never saw its source dataset.
 */
import { readNumber } from "./metrics";

export type Selection = "val_sel" | "source_cv" | null;

export type ComparisonRow = {
  modelVersion: string;
  family: string;
  featureSet: string;
  senderSubset: boolean;
  selection: Selection;
  served: boolean;
  accuracy: number | null;
  macroF1: number | null;
  spamPrecision: number | null;
  spamRecall: number | null;
  spamF1: number | null;
  legitF1: number | null;
  rocAuc: number | null;
  recallAtFpr1: number | null;
  latencyP95: number | null;
  heldOutMacroF1: number | null;
  heldOutSpamF1: number | null;
};

export type SortKey = Exclude<
  keyof ComparisonRow,
  "modelVersion" | "family" | "featureSet" | "senderSubset" | "selection" | "served"
>;

type Obj = Record<string, unknown>;

const asObj = (v: unknown): Obj | null =>
  typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Obj) : null;
const asStr = (v: unknown): string => (typeof v === "string" ? v : "");

export function comparisonRows(
  report: Obj | null | undefined,
  servedVersion: string | null | undefined,
): ComparisonRow[] {
  const runs = report?.runs;
  if (!Array.isArray(runs)) return [];
  return runs.flatMap((raw): ComparisonRow[] => {
    const run = asObj(raw);
    if (!run) return [];
    const m = asObj(run.metrics);
    const unseen = asObj(asObj(asObj(run.held_out)?.pooled)?.unseen);
    const method = asStr(asObj(run.selection)?.method);
    const version = asStr(run.model_version);
    return [
      {
        modelVersion: version,
        family: asStr(run.family),
        featureSet: asStr(run.feature_set),
        senderSubset: run.eval_subset === "sender_present",
        selection: method === "val_sel" || method === "source_cv" ? method : null,
        served: version !== "" && version === servedVersion,
        accuracy: readNumber(m, "accuracy"),
        macroF1: readNumber(m, "macro_f1"),
        spamPrecision: readNumber(m, "per_class", "spam", "precision"),
        spamRecall: readNumber(m, "per_class", "spam", "recall"),
        spamF1: readNumber(m, "per_class", "spam", "f1"),
        legitF1: readNumber(m, "per_class", "legitimate", "f1"),
        rocAuc: readNumber(m, "roc_auc"),
        recallAtFpr1: readNumber(m, "spam_recall_at_fpr_1pct"),
        latencyP95: readNumber(m, "latency_ms_p95"),
        heldOutMacroF1: readNumber(unseen, "macro_f1"),
        heldOutSpamF1: readNumber(unseen, "per_class", "spam", "f1"),
      },
    ];
  });
}

/** Sorted copy; `null` values always go last, whatever the direction. */
export function sortRows(
  rows: ComparisonRow[],
  key: SortKey,
  dir: "asc" | "desc",
): ComparisonRow[] {
  const sign = dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = a[key];
    const y = b[key];
    if (x === null && y === null) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    return (x - y) * sign;
  });
}

/** Lower is better only for latency; used to pick the default sort direction of a column. */
export function defaultDir(key: SortKey): "asc" | "desc" {
  return key === "latencyP95" ? "asc" : "desc";
}

export const SELECTION_LABEL: Record<Exclude<Selection, null>, string> = {
  val_sel: "tuned on validation",
  source_cv: "tuned by dataset CV",
};
