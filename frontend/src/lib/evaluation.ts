/**
 * Views over `/metrics.test_report` and `/metrics.error_analysis` (ML.md §7.4, §9; ML-10).
 *
 * Both files are written by `ml.scripts.final_test`. Their shape is owned by ML and not typed in
 * the API schema, so every value is read defensively: anything missing is `null` and the UI
 * shows "—", never an invented number.
 */
import { readNumber } from "./metrics";

type Obj = Record<string, unknown>;

const asObj = (v: unknown): Obj | null =>
  typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Obj) : null;
const asStr = (v: unknown): string | null => (typeof v === "string" ? v : null);
const asArr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

export type TestHeadline = {
  key: string;
  label: string;
  test: number | null;
  validation: number | null;
  /** true when a higher value is better (sets the colour of the delta) */
  higherIsBetter: boolean;
};

export type SourceRow = {
  source: string;
  n: number | null;
  nLegit: number | null;
  nSpam: number | null;
  accuracy: number | null;
  fpr: number | null;
  fnr: number | null;
  errors: number | null;
};

export type ReliabilityBin = {
  low: number;
  high: number;
  n: number;
  predicted: number;
  observed: number;
};

export type TestReportView = {
  modelVersion: string | null;
  generatedAt: string | null;
  gitSha: string | null;
  n: number | null;
  nLegit: number | null;
  nSpam: number | null;
  headline: TestHeadline[];
  /** [[TN, FP], [FN, TP]] with rows = true label (legitimate, spam) */
  confusion: [[number, number], [number, number]] | null;
  bySource: SourceRow[];
  routing: {
    threshold: number | null;
    routedShare: number | null;
    nRouted: number | null;
    spamSkipRate: number | null;
    nSpamSkipped: number | null;
  };
  reliability: ReliabilityBin[];
  brier: number | null;
  latencyP95: number | null;
  servedPathAgreement: number | null;
};

const HEADLINE: { key: string; label: string; path: string[]; higherIsBetter: boolean }[] = [
  { key: "macro_f1", label: "Macro-F1", path: ["macro_f1"], higherIsBetter: true },
  {
    key: "spam_precision",
    label: "Spam precision",
    path: ["per_class", "spam", "precision"],
    higherIsBetter: true,
  },
  {
    key: "spam_recall",
    label: "Spam recall",
    path: ["per_class", "spam", "recall"],
    higherIsBetter: true,
  },
  { key: "fpr", label: "FPR (legit → spam)", path: ["fpr_legitimate"], higherIsBetter: false },
  { key: "fnr", label: "FNR (spam → legit)", path: ["fnr_spam"], higherIsBetter: false },
  {
    key: "recall_at_fpr_1pct",
    label: "Spam recall @ 1% FPR",
    path: ["spam_recall_at_fpr_1pct"],
    higherIsBetter: true,
  },
  { key: "roc_auc", label: "ROC-AUC", path: ["roc_auc"], higherIsBetter: true },
  { key: "pr_auc", label: "PR-AUC", path: ["pr_auc"], higherIsBetter: true },
];

function confusion(metrics: Obj | null): TestReportView["confusion"] {
  const m = asArr(asObj(metrics?.confusion_matrix)?.matrix);
  const cell = (r: number, c: number) => {
    const v = asArr(m[r])[c];
    return typeof v === "number" && Number.isFinite(v) ? v : null;
  };
  const [tn, fp, fn, tp] = [cell(0, 0), cell(0, 1), cell(1, 0), cell(1, 1)];
  if (tn === null || fp === null || fn === null || tp === null) return null;
  return [
    [tn, fp],
    [fn, tp],
  ];
}

/** `null` when there is no report, it is a mock, or it has no `metrics` object. */
export function testReportView(report: Obj | null | undefined): TestReportView | null {
  if (!report || report.is_placeholder === true) return null;
  const metrics = asObj(report.metrics);
  if (!metrics) return null;
  const val = asObj(report.validation);
  const routing = asObj(report.routing);
  const byLabel = asObj(report.n_by_label);
  return {
    modelVersion: asStr(report.model_version),
    generatedAt: asStr(report.generated_at),
    gitSha: asStr(report.git_sha),
    n: readNumber(report, "n"),
    nLegit: readNumber(byLabel, "legitimate"),
    nSpam: readNumber(byLabel, "spam"),
    headline: HEADLINE.map((h) => ({
      key: h.key,
      label: h.label,
      test: readNumber(metrics, ...h.path),
      validation: readNumber(val, ...h.path),
      higherIsBetter: h.higherIsBetter,
    })),
    confusion: confusion(metrics),
    bySource: asArr(report.by_source).flatMap((raw): SourceRow[] => {
      const r = asObj(raw);
      const source = asStr(r?.source);
      if (!r || !source) return [];
      return [
        {
          source,
          n: readNumber(r, "n"),
          nLegit: readNumber(r, "n_legitimate"),
          nSpam: readNumber(r, "n_spam"),
          accuracy: readNumber(r, "accuracy"),
          fpr: readNumber(r, "fpr"),
          fnr: readNumber(r, "fnr"),
          errors: readNumber(r, "errors"),
        },
      ];
    }),
    routing: {
      threshold: readNumber(routing, "routing_legit_threshold"),
      routedShare: readNumber(routing, "routed_share"),
      nRouted: readNumber(routing, "n_routed"),
      spamSkipRate: readNumber(routing, "spam_skip_rate"),
      nSpamSkipped: readNumber(routing, "n_spam_skipped"),
    },
    reliability: asArr(report.reliability).flatMap((raw): ReliabilityBin[] => {
      const b = asObj(raw);
      const [low, high, n, predicted, observed] = [
        readNumber(b, "bin_low"),
        readNumber(b, "bin_high"),
        readNumber(b, "n"),
        readNumber(b, "mean_p_spam"),
        readNumber(b, "frac_spam"),
      ];
      if (low === null || high === null || n === null || predicted === null || observed === null)
        return [];
      return [{ low, high, n, predicted, observed }];
    }),
    brier: readNumber(metrics, "brier"),
    latencyP95: readNumber(metrics, "latency_ms_p95"),
    servedPathAgreement: readNumber(asObj(report.served_path_check), "label_agreement"),
  };
}

/** Row-normalised share of a confusion-matrix cell (share of that true class). */
export function rowShare(matrix: [[number, number], [number, number]], r: 0 | 1, c: 0 | 1) {
  const total = matrix[r][0] + matrix[r][1];
  return total ? matrix[r][c] / total : null;
}

// --- error analysis ---------------------------------------------------------------------------

export type ErrorKind = "false_positive" | "false_negative";

export type ErrorItem = {
  id: string;
  kind: ErrorKind;
  source: string;
  trueLabel: string;
  predLabel: string;
  confidence: number | null;
  pSpam: number | null;
  category: string;
  subject: string;
  text: string;
};

export type ErrorSummary = {
  count: number | null;
  bySource: { key: string; value: number }[];
  byCategory: { key: string; value: number }[];
};

export type ErrorAnalysisView = {
  modelVersion: string | null;
  categoryMethod: string | null;
  maxPerKind: number | null;
  summary: Record<ErrorKind, ErrorSummary>;
  items: ErrorItem[];
};

const KINDS: ErrorKind[] = ["false_positive", "false_negative"];

function counts(v: unknown): { key: string; value: number }[] {
  return Object.entries(asObj(v) ?? {})
    .filter((e): e is [string, number] => typeof e[1] === "number" && Number.isFinite(e[1]))
    .map(([key, value]) => ({ key, value }))
    .sort((a, b) => b.value - a.value);
}

export function errorAnalysisView(doc: Obj | null | undefined): ErrorAnalysisView | null {
  if (!doc || doc.is_placeholder === true) return null;
  const summary = asObj(doc.summary);
  if (!summary) return null;
  const sum = (kind: ErrorKind): ErrorSummary => {
    const s = asObj(summary[kind]);
    return {
      count: readNumber(s, "count"),
      bySource: counts(s?.by_source),
      byCategory: counts(s?.by_category),
    };
  };
  return {
    modelVersion: asStr(doc.model_version),
    categoryMethod: asStr(doc.category_method),
    maxPerKind: readNumber(doc, "max_per_kind"),
    summary: { false_positive: sum("false_positive"), false_negative: sum("false_negative") },
    items: asArr(doc.items).flatMap((raw): ErrorItem[] => {
      const i = asObj(raw);
      const kind = i?.kind;
      if (!i || !KINDS.includes(kind as ErrorKind)) return [];
      return [
        {
          id: asStr(i.id) ?? "",
          kind: kind as ErrorKind,
          source: asStr(i.source) ?? "—",
          trueLabel: asStr(i.true_label) ?? "—",
          predLabel: asStr(i.pred_label) ?? "—",
          confidence: readNumber(i, "confidence"),
          pSpam: readNumber(i, "p_spam"),
          category: asStr(i.category) ?? "—",
          subject: asStr(i.subject) ?? "",
          text: asStr(i.text) ?? "",
        },
      ];
    }),
  };
}

export type ErrorFilter = "all" | ErrorKind;

/** Filter by kind and category ("" = any), most confident mistakes first. */
export function filterErrors(items: ErrorItem[], kind: ErrorFilter, category = ""): ErrorItem[] {
  return items
    .filter((i) => (kind === "all" || i.kind === kind) && (!category || i.category === category))
    .sort((a, b) => (b.confidence ?? -1) - (a.confidence ?? -1));
}

export const KIND_TEXT: Record<ErrorKind, string> = {
  false_positive: "False positive",
  false_negative: "False negative",
};
