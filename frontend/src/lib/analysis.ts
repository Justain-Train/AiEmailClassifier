/**
 * Views over `/metrics.training_size` (ML-7, ML.md §7.2) and `/metrics.feature_analysis`
 * (ML-9, ML.md §8). Shapes are owned by ML and read defensively: missing values are `null`.
 */
import { readNumber } from "./metrics";

type Obj = Record<string, unknown>;

const asObj = (v: unknown): Obj | null =>
  typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Obj) : null;
const asStr = (v: unknown): string | null => (typeof v === "string" ? v : null);
const asArr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

/** Categorical series colours (dataviz reference palette, dark steps; validated on #0f0f14).
 *  Assigned by the model's position in the file's `models` list, never by rank. */
export const SERIES_COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"] as const;

// --- training size ----------------------------------------------------------------------------

export type SizeMetric = "macro_f1" | "spam_recall" | "spam_recall_at_fpr_1pct" | "train_macro_f1";

export const SIZE_METRIC_TEXT: Record<SizeMetric, string> = {
  macro_f1: "Macro-F1",
  spam_recall: "Spam recall",
  spam_recall_at_fpr_1pct: "Spam recall @ 1% FPR",
  train_macro_f1: "Train macro-F1",
};

export type SizePoint = {
  fraction: number;
  nTrain: number | null;
  nSeeds: number | null;
  mean: number;
  std: number;
};
export type SizeSeries = { name: string; color: string; points: SizePoint[] };

export function trainingSizeSeries(doc: Obj | null | undefined, metric: SizeMetric): SizeSeries[] {
  if (!doc || doc.is_placeholder === true) return [];
  const summary = asArr(doc.summary)
    .map(asObj)
    .filter((s): s is Obj => s !== null);
  const order = [
    ...asArr(doc.models).map((m) => asStr(asObj(m)?.name)),
    ...summary.map((s) => asStr(s.name)),
  ].filter((n): n is string => n !== null);
  const names = [...new Set(order)];
  return names.flatMap((name, i): SizeSeries[] => {
    const points = summary
      .filter((s) => s.name === name)
      .flatMap((s): SizePoint[] => {
        const fraction = readNumber(s, "train_fraction");
        const mean = readNumber(s, metric, "mean");
        if (fraction === null || mean === null) return [];
        return [
          {
            fraction,
            nTrain: readNumber(s, "n_train_mean"),
            nSeeds: readNumber(s, "n_seeds"),
            mean,
            std: readNumber(s, metric, "std") ?? 0,
          },
        ];
      })
      .sort((a, b) => a.fraction - b.fraction);
    if (!points.length) return [];
    return [{ name, color: SERIES_COLORS[i % SERIES_COLORS.length]!, points }];
  });
}

/** One row per training fraction, keyed by series name, for a line chart. */
export function sizeChartRows(series: SizeSeries[]): Record<string, number | [number, number]>[] {
  const fractions = [...new Set(series.flatMap((s) => s.points.map((p) => p.fraction)))].sort(
    (a, b) => a - b,
  );
  return fractions.map((fraction) => {
    const row: Record<string, number | [number, number]> = { fraction: fraction * 100 };
    for (const s of series) {
      const p = s.points.find((q) => q.fraction === fraction);
      if (p) {
        row[s.name] = p.mean;
        row[`${s.name}__band`] = [p.mean - p.std, p.mean + p.std];
      }
    }
    return row;
  });
}

/** y-axis domain around the data (with ±std), padded, clamped to [0, 1]. */
export function sizeDomain(series: SizeSeries[]): [number, number] {
  const vals = series.flatMap((s) => s.points.flatMap((p) => [p.mean - p.std, p.mean + p.std]));
  if (!vals.length) return [0, 1];
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const pad = Math.max((hi - lo) * 0.1, 0.005);
  return [
    Math.max(0, Math.floor((lo - pad) * 100) / 100),
    Math.min(1, Math.ceil((hi + pad) * 100) / 100),
  ];
}

// --- feature analysis ---------------------------------------------------------------------------

export type Weighted = { name: string; display: string; group: string; weight: number };
export type CoefView = {
  modelVersion: string;
  featureSet: string;
  spam: Weighted[];
  legitimate: Weighted[];
  structured: Weighted[];
};
export type PermRow = {
  display: string;
  group: string;
  mean: number;
  std: number;
  impurity: number | null;
};
export type AblationRow = {
  dropped: string;
  nFeatures: number | null;
  macroF1: number | null;
  deltaMacroF1: number | null;
  spamRecall: number | null;
  deltaSpamRecall: number | null;
};
export type AblationView = {
  name: string;
  modelVersion: string | null;
  baselineMacroF1: number | null;
  baselineSpamRecall: number | null;
  drops: AblationRow[];
};
export type FeatureAnalysisView = {
  coefficients: CoefView[];
  permutation: {
    modelVersion: string | null;
    nRows: number | null;
    nRepeats: number | null;
    baselineMacroF1: number | null;
    rows: PermRow[];
  } | null;
  ablation: AblationView[];
};

function weighted(v: unknown): Weighted[] {
  return asArr(v).flatMap((raw): Weighted[] => {
    const r = asObj(raw);
    const display = asStr(r?.display);
    const weight = readNumber(r, "weight");
    if (!r || display === null || weight === null) return [];
    return [{ name: asStr(r.name) ?? display, display, group: asStr(r.group) ?? "—", weight }];
  });
}

export function featureAnalysisView(doc: Obj | null | undefined): FeatureAnalysisView | null {
  if (!doc || doc.is_placeholder === true) return null;
  const coefficients = asArr(doc.coefficients).flatMap((raw): CoefView[] => {
    const c = asObj(raw);
    const v = asStr(c?.model_version);
    if (!c || !v) return [];
    return [
      {
        modelVersion: v,
        featureSet: asStr(c.feature_set) ?? "—",
        spam: weighted(c.spam),
        legitimate: weighted(c.legitimate),
        structured: weighted(c.structured),
      },
    ];
  });
  const p = asObj(doc.permutation_importance);
  const permutation = p
    ? {
        modelVersion: asStr(p.model_version),
        nRows: readNumber(p, "n_rows"),
        nRepeats: readNumber(p, "n_repeats"),
        baselineMacroF1: readNumber(p, "baseline_macro_f1"),
        rows: asArr(p.features).flatMap((raw): PermRow[] => {
          const r = asObj(raw);
          const display = asStr(r?.display);
          const mean = readNumber(r, "permutation_mean");
          if (!r || display === null || mean === null) return [];
          return [
            {
              display,
              group: asStr(r.group) ?? "—",
              mean,
              std: readNumber(r, "permutation_std") ?? 0,
              impurity: readNumber(r, "impurity"),
            },
          ];
        }),
      }
    : null;
  const ablation = asArr(doc.ablation).flatMap((raw): AblationView[] => {
    const a = asObj(raw);
    if (!a) return [];
    const base = asObj(a.baseline);
    return [
      {
        name: asStr(a.name) ?? "—",
        modelVersion: asStr(a.model_version),
        baselineMacroF1: readNumber(base, "macro_f1"),
        baselineSpamRecall: readNumber(base, "spam_recall"),
        drops: asArr(a.drops).flatMap((d): AblationRow[] => {
          const r = asObj(d);
          const dropped = asStr(r?.dropped);
          if (!r || !dropped) return [];
          return [
            {
              dropped,
              nFeatures: readNumber(r, "n_features"),
              macroF1: readNumber(r, "macro_f1"),
              deltaMacroF1: readNumber(r, "delta_macro_f1"),
              spamRecall: readNumber(r, "spam_recall"),
              deltaSpamRecall: readNumber(r, "delta_spam_recall"),
            },
          ];
        }),
      },
    ];
  });
  if (!coefficients.length && !permutation && !ablation.length) return null;
  return { coefficients, permutation, ablation };
}

/** Bar width as a share of the largest absolute value in the list (0–1). */
export function barShare(value: number, all: number[]): number {
  const max = Math.max(...all.map(Math.abs), 0);
  return max > 0 ? Math.abs(value) / max : 0;
}
