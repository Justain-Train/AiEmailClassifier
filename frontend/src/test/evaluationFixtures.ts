/** Test-only shapes of the files ml.scripts.final_test writes (not shown in the UI). */
export const TEST_REPORT = {
  is_placeholder: false,
  split: "test",
  model_version: "lr-b",
  n: 100,
  n_by_label: { legitimate: 60, spam: 40 },
  metrics: {
    macro_f1: 0.95,
    per_class: { spam: { precision: 0.9, recall: 0.92 } },
    fpr_legitimate: 0.04,
    fnr_spam: 0.08,
    confusion_matrix: {
      labels: ["legitimate", "spam"],
      matrix: [
        [58, 2],
        [3, 37],
      ],
    },
    brier: 0.03,
  },
  validation: { macro_f1: 0.96, fpr_legitimate: 0.05 },
  by_source: [{ source: "A", n: 10, fpr: null, fnr: 0.1 }, { n: 3 }],
  routing: { routing_legit_threshold: 0.75, routed_share: 0.5, spam_skip_rate: 0.01 },
  reliability: [{ bin_low: 0, bin_high: 0.1, n: 5, mean_p_spam: 0.02, frac_spam: 0 }, {}],
};

export const ERROR_ANALYSIS = {
  is_placeholder: false,
  model_version: "lr-b",
  category_method: "rules",
  max_per_kind: 50,
  summary: {
    false_positive: { count: 2, by_source: { A: 1, B: 1 }, by_category: { other: 2 } },
    false_negative: { count: 3, by_source: { C: 3 }, by_category: { "link-only": 1, other: 2 } },
  },
  items: [
    {
      id: "a",
      kind: "false_positive",
      category: "other",
      confidence: 0.6,
      subject: "s1",
      text: "t",
    },
    { id: "b", kind: "false_negative", category: "link-only", confidence: 0.9, subject: "s2" },
    { id: "c", kind: "false_negative", category: "other", confidence: 0.7 },
    { id: "d", kind: "bogus" },
  ],
};

const pt = (name: string, f: number, mean: number, std: number) => ({
  name,
  train_fraction: f,
  n_seeds: f === 1 ? 1 : 3,
  n_train_mean: 1000 * f,
  macro_f1: { mean, std },
  spam_recall: { mean: mean - 0.01, std },
});

export const TRAINING_SIZE = {
  is_placeholder: false,
  models: [{ name: "logreg-text" }, { name: "mnb-text" }],
  summary: [
    pt("mnb-text", 0.1, 0.9, 0.01),
    pt("logreg-text", 1.0, 0.98, 0),
    pt("logreg-text", 0.1, 0.95, 0.004),
    pt("mnb-text", 1.0, 0.94, 0),
  ],
};

const w = (display: string, weight: number, group = "text") => ({
  name: `token:${display}`,
  display,
  group,
  weight,
});

export const FEATURE_ANALYSIS = {
  is_placeholder: false,
  coefficients: [
    {
      model_version: "lr-text",
      feature_set: "text",
      spam: [w("click", 5), w("free", 2.5)],
      legitimate: [w("enron", -6)],
    },
    {
      model_version: "lr-combined",
      feature_set: "combined",
      spam: [w("viagra", 4)],
      legitimate: [w("thanks", -3)],
      structured: [{ name: "has_ip_url", display: "has_ip_url", group: "url", weight: 1.2 }],
    },
  ],
  permutation_importance: {
    model_version: "rf",
    n_rows: 4000,
    n_repeats: 5,
    baseline_macro_f1: 0.8,
    features: [
      {
        display: "body_len_log",
        group: "structure",
        permutation_mean: 0.1,
        permutation_std: 0.01,
        impurity: 0.3,
      },
      {
        display: "has_html",
        group: "structure",
        permutation_mean: -0.001,
        permutation_std: 0.0,
        impurity: 0.01,
      },
    ],
  },
  ablation: [
    {
      name: "logreg-combined",
      baseline: { macro_f1: 0.98, spam_recall: 0.97 },
      drops: [{ dropped: "url", n_features: 7, delta_macro_f1: -0.002, delta_spam_recall: 0.001 }],
    },
  ],
};
