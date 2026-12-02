import { describe, expect, it } from "vitest";
import {
  barShare,
  featureAnalysisView,
  SERIES_COLORS,
  sizeChartRows,
  sizeDomain,
  trainingSizeSeries,
} from "./analysis";
import { FEATURE_ANALYSIS, TRAINING_SIZE } from "@/test/evaluationFixtures";

describe("training size", () => {
  it("builds series in file model order with fixed colours, points sorted", () => {
    const s = trainingSizeSeries(TRAINING_SIZE, "macro_f1");
    expect(s.map((x) => x.name)).toEqual(["logreg-text", "mnb-text"]);
    expect(s.map((x) => x.color)).toEqual([SERIES_COLORS[0], SERIES_COLORS[1]]);
    expect(s[0]!.points.map((p) => p.fraction)).toEqual([0.1, 1]);
    expect(trainingSizeSeries(TRAINING_SIZE, "spam_recall")[0]!.points[0]!.mean).toBeCloseTo(0.94);
  });

  it("colour follows the model when another metric drops a series", () => {
    const s = trainingSizeSeries(TRAINING_SIZE, "train_macro_f1");
    expect(s).toEqual([]);
    const partial = {
      ...TRAINING_SIZE,
      summary: TRAINING_SIZE.summary.filter((r) => r.name === "mnb-text"),
    };
    expect(trainingSizeSeries(partial, "macro_f1")[0]!.color).toBe(SERIES_COLORS[1]);
  });

  it("chart rows and domain", () => {
    const s = trainingSizeSeries(TRAINING_SIZE, "macro_f1");
    const rows = sizeChartRows(s);
    expect(rows.map((r) => r.fraction)).toEqual([10, 100]);
    expect(rows[0]!["logreg-text__band"]).toEqual([0.946, 0.954]);
    const [lo, hi] = sizeDomain(s);
    expect(lo).toBeLessThanOrEqual(0.89);
    expect(hi).toBeGreaterThanOrEqual(0.98);
    expect(hi).toBeLessThanOrEqual(1);
    expect(trainingSizeSeries(null, "macro_f1")).toEqual([]);
    expect(trainingSizeSeries({ ...TRAINING_SIZE, is_placeholder: true }, "macro_f1")).toEqual([]);
  });
});

describe("feature analysis", () => {
  it("parses coefficients, permutation and ablation", () => {
    const v = featureAnalysisView(FEATURE_ANALYSIS)!;
    expect(v.coefficients.map((c) => c.modelVersion)).toEqual(["lr-text", "lr-combined"]);
    expect(v.coefficients[1]!.structured[0]!.group).toBe("url");
    expect(v.permutation?.rows).toHaveLength(2);
    expect(v.ablation[0]!.drops[0]).toMatchObject({ dropped: "url", deltaMacroF1: -0.002 });
    expect(featureAnalysisView({})).toBeNull();
    expect(featureAnalysisView({ ...FEATURE_ANALYSIS, is_placeholder: true })).toBeNull();
  });

  it("bar share uses absolute values", () => {
    expect(barShare(-6, [5, -6])).toBe(1);
    expect(barShare(3, [0, 6])).toBe(0.5);
    expect(barShare(0, [])).toBe(0);
  });
});
