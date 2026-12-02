import { describe, expect, it } from "vitest";
import { errorAnalysisView, filterErrors, rowShare, testReportView } from "./evaluation";
import { headlineMetrics } from "./metrics";
import { ERROR_ANALYSIS, TEST_REPORT } from "@/test/evaluationFixtures";

describe("test report view", () => {
  it("reads metrics, validation and nested sections defensively", () => {
    const v = testReportView(TEST_REPORT)!;
    expect(v.modelVersion).toBe("lr-b");
    const h = Object.fromEntries(v.headline.map((x) => [x.key, x]));
    expect(h.macro_f1).toMatchObject({ test: 0.95, validation: 0.96 });
    expect(h.spam_recall?.test).toBe(0.92);
    expect(h.roc_auc).toMatchObject({ test: null, validation: null });
    expect(v.confusion).toEqual([
      [58, 2],
      [3, 37],
    ]);
    expect(rowShare(v.confusion!, 1, 0)).toBeCloseTo(3 / 40);
    expect(v.bySource).toHaveLength(1);
    expect(v.bySource[0]).toMatchObject({ source: "A", fpr: null, fnr: 0.1 });
    expect(v.reliability).toHaveLength(1);
    expect(v.routing.routedShare).toBe(0.5);
  });

  it("returns null for missing, mock or malformed reports", () => {
    expect(testReportView(null)).toBeNull();
    expect(testReportView({ ...TEST_REPORT, is_placeholder: true })).toBeNull();
    expect(testReportView({ macro_f1: 0.9 })).toBeNull();
    expect(
      testReportView({ metrics: { confusion_matrix: { matrix: [[1]] } } })?.confusion,
    ).toBeNull();
  });

  it("overview headline reads the nested final_test format", () => {
    const h = Object.fromEntries(headlineMetrics(TEST_REPORT).map((m) => [m.key, m.value]));
    expect(h).toEqual({ macro_f1: 0.95, spam_recall: 0.92, fpr: 0.04, fnr: 0.08 });
  });
});

describe("error analysis view", () => {
  it("parses summary and items, dropping unknown kinds", () => {
    const v = errorAnalysisView(ERROR_ANALYSIS)!;
    expect(v.summary.false_negative.count).toBe(3);
    expect(v.summary.false_negative.byCategory[0]).toEqual({ key: "other", value: 2 });
    expect(v.items.map((i) => i.id)).toEqual(["a", "b", "c"]);
    expect(v.items[2]).toMatchObject({ subject: "", text: "", source: "—" });
    expect(errorAnalysisView({ items: [] })).toBeNull();
  });

  it("filters by kind and category, most confident first", () => {
    const items = errorAnalysisView(ERROR_ANALYSIS)!.items;
    expect(filterErrors(items, "all").map((i) => i.id)).toEqual(["b", "c", "a"]);
    expect(filterErrors(items, "false_negative", "other").map((i) => i.id)).toEqual(["c"]);
  });
});
