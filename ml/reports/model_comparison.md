# Model comparison (ML-3 / ML-5)

_Generated from `artifacts/metrics/model_comparison.json` (2026-12-02T20:25:06.980015+00:00). Do not edit by hand. All scores are on `val_sel` (validation); the test split is not used. Runs on the `metadata` feature set are scored only on emails with a sender._

## Validation (in-distribution)

| model_version | spam P | spam R | spam F1 | macro-F1 | recall@FPR<=1% | train macro-F1 | p95 ms |
|---|---|---|---|---|---|---|---|
| `logreg-text-20261202-c8510ff` | 0.985 | 0.994 | 0.989 | 0.989 | 0.981 | - | 1.237 |
| `logreg-text-20261202-c8510ff-ml5` | 0.984 | 0.992 | 0.988 | 0.987 | 0.985 | 1.000 | 3.125 |
| `logreg-combined-20261202-c8510ff-ml5` | 0.986 | 0.991 | 0.988 | 0.988 | 0.986 | 1.000 | 4.667 |
| `mnb-text-20261202-c8510ff-ml5` | 0.989 | 0.975 | 0.982 | 0.981 | 0.971 | 0.989 | 3.272 |
| `random_forest-metadata-20261202-c8510ff-ml5` | 0.962 | 0.953 | 0.957 | 0.951 | 0.872 | 1.000 | 30.930 |
| `random_forest-combined-20261202-c8510ff-ml5` | 0.979 | 0.986 | 0.982 | 0.981 | 0.975 | 1.000 | 60.196 |
| `logreg-text-20261202-c8510ff-ml5-scv` | 0.979 | 0.989 | 0.984 | 0.983 | 0.970 | 0.991 | 2.919 |
| `logreg-combined-20261202-c8510ff-ml5-scv` | 0.982 | 0.991 | 0.986 | 0.986 | 0.979 | 0.997 | 5.081 |
| `mnb-text-20261202-c8510ff-ml5-scv` | 0.982 | 0.972 | 0.977 | 0.976 | 0.938 | 0.981 | 3.606 |

`train macro-F1` far above `macro-F1` would mean classic overfitting.

## Held-out sources (generalisation to a new corpus)

Each source's `val_sel` emails, scored by the whole pipeline refit **without** that source. *Skips agents* = share of that source's spam with P(legit) >= T_legit, i.e. never seen by the agents.

| model_version | mean macro-F1 seen | mean macro-F1 held out | Nazario recall held out | Nazario spam skipping agents | Nigerian recall held out |
|---|---|---|---|---|---|
| `logreg-text-20261202-c8510ff` | not measured | | | | |
| `logreg-text-20261202-c8510ff-ml5` | 0.977 | 0.897 | 55.2% | 44.0% | 99.2% |
| `logreg-combined-20261202-c8510ff-ml5` | 0.977 | 0.878 | 54.3% | 40.5% | 98.8% |
| `mnb-text-20261202-c8510ff-ml5` | 0.964 | 0.856 | 40.5% | 19.0% | 98.4% |
| `random_forest-metadata-20261202-c8510ff-ml5` | 0.923 | 0.610 | 19.0% | 28.4% | 77.8% |
| `random_forest-combined-20261202-c8510ff-ml5` | 0.977 | 0.852 | 65.5% | 14.7% | 99.2% |
| `logreg-text-20261202-c8510ff-ml5-scv` | 0.969 | 0.903 | 58.6% | 32.8% | 99.2% |
| `logreg-combined-20261202-c8510ff-ml5-scv` | 0.975 | 0.877 | 55.2% | 37.1% | 98.8% |
| `mnb-text-20261202-c8510ff-ml5-scv` | 0.952 | 0.881 | 47.4% | 17.2% | 97.6% |

## Grids

`val_sel` selection = best spam recall at FPR <= 1% on val_sel (ML.md §5). `source_cv` selection = best pooled macro-F1 in leave-one-source-out CV on the train split, so the held-out scores above stay free of selection bias.

**`logreg-text-20261202-c8510ff-ml5`**: selected `{'C': 10.0}` by `spam_recall_at_fpr_1pct` (val_sel)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'C': 0.1}` | 0.901 | 0.970 | 0.974 | - |
| `{'C': 0.3}` | 0.941 | 0.977 | 0.983 | - |
| `{'C': 1.0}` | 0.970 | 0.983 | 0.991 | - |
| `{'C': 3.0}` | 0.979 | 0.986 | 0.997 | - |
| `{'C': 10.0}` | 0.985 | 0.987 | 1.000 | - |

**`logreg-combined-20261202-c8510ff-ml5`**: selected `{'C': 10.0}` by `spam_recall_at_fpr_1pct` (val_sel)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'C': 0.1}` | 0.838 | 0.959 | 0.962 | - |
| `{'C': 0.3}` | 0.923 | 0.975 | 0.979 | - |
| `{'C': 1.0}` | 0.966 | 0.983 | 0.990 | - |
| `{'C': 3.0}` | 0.979 | 0.985 | 0.997 | - |
| `{'C': 10.0}` | 0.986 | 0.988 | 1.000 | - |

**`mnb-text-20261202-c8510ff-ml5`**: selected `{'alpha': 0.003}` by `spam_recall_at_fpr_1pct` (val_sel)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'alpha': 0.003}` | 0.971 | 0.979 | 0.989 | - |
| `{'alpha': 0.01}` | 0.970 | 0.979 | 0.988 | - |
| `{'alpha': 0.03}` | 0.970 | 0.979 | 0.987 | - |
| `{'alpha': 0.1}` | 0.967 | 0.978 | 0.986 | - |
| `{'alpha': 0.3}` | 0.954 | 0.977 | 0.985 | - |
| `{'alpha': 1.0}` | 0.938 | 0.973 | 0.981 | - |

**`random_forest-metadata-20261202-c8510ff-ml5`**: selected `{'max_depth': None, 'min_samples_leaf': 1}` by `spam_recall_at_fpr_1pct` (val_sel)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'max_depth': 10, 'min_samples_leaf': 1}` | 0.829 | 0.931 | 0.941 | - |
| `{'max_depth': 10, 'min_samples_leaf': 5}` | 0.823 | 0.930 | 0.934 | - |
| `{'max_depth': 20, 'min_samples_leaf': 1}` | 0.865 | 0.951 | 0.984 | - |
| `{'max_depth': 20, 'min_samples_leaf': 5}` | 0.845 | 0.944 | 0.956 | - |
| `{'max_depth': None, 'min_samples_leaf': 1}` | 0.872 | 0.954 | 1.000 | - |
| `{'max_depth': None, 'min_samples_leaf': 5}` | 0.847 | 0.943 | 0.956 | - |

**`random_forest-combined-20261202-c8510ff-ml5`**: selected `{'max_depth': None, 'min_samples_leaf': 1}` by `spam_recall_at_fpr_1pct` (val_sel)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'max_depth': 20, 'min_samples_leaf': 1}` | 0.970 | 0.982 | 0.999 | - |
| `{'max_depth': 20, 'min_samples_leaf': 5}` | 0.971 | 0.980 | 0.995 | - |
| `{'max_depth': None, 'min_samples_leaf': 1}` | 0.975 | 0.981 | 1.000 | - |
| `{'max_depth': None, 'min_samples_leaf': 5}` | 0.969 | 0.981 | 0.996 | - |

**`logreg-text-20261202-c8510ff-ml5-scv`**: selected `{'C': 1.0, 'tfidf.min_df': 3}` by `source_cv_macro_f1` (source_cv)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'C': 0.03, 'tfidf.min_df': 3}` | 0.847 | 0.961 | 0.962 | 0.859 |
| `{'C': 0.1, 'tfidf.min_df': 3}` | 0.901 | 0.970 | 0.974 | 0.883 |
| `{'C': 0.3, 'tfidf.min_df': 3}` | 0.941 | 0.977 | 0.983 | 0.893 |
| `{'C': 1.0, 'tfidf.min_df': 3}` | 0.970 | 0.983 | 0.991 | 0.900 |
| `{'C': 3.0, 'tfidf.min_df': 3}` | 0.979 | 0.986 | 0.997 | 0.894 |
| `{'C': 10.0, 'tfidf.min_df': 3}` | 0.985 | 0.987 | 1.000 | 0.885 |
| `{'C': 0.03, 'tfidf.min_df': 20}` | 0.849 | 0.959 | 0.961 | 0.852 |
| `{'C': 0.1, 'tfidf.min_df': 20}` | 0.905 | 0.970 | 0.974 | 0.878 |
| `{'C': 0.3, 'tfidf.min_df': 20}` | 0.937 | 0.977 | 0.982 | 0.891 |
| `{'C': 1.0, 'tfidf.min_df': 20}` | 0.968 | 0.982 | 0.991 | 0.887 |
| `{'C': 3.0, 'tfidf.min_df': 20}` | 0.979 | 0.986 | 0.996 | 0.880 |
| `{'C': 10.0, 'tfidf.min_df': 20}` | 0.983 | 0.987 | 1.000 | 0.881 |

**`logreg-combined-20261202-c8510ff-ml5-scv`**: selected `{'C': 3.0}` by `source_cv_macro_f1` (source_cv)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'C': 0.03}` | 0.646 | 0.931 | 0.934 | 0.699 |
| `{'C': 0.1}` | 0.838 | 0.959 | 0.962 | 0.749 |
| `{'C': 0.3}` | 0.923 | 0.975 | 0.979 | 0.806 |
| `{'C': 1.0}` | 0.966 | 0.983 | 0.990 | 0.844 |
| `{'C': 3.0}` | 0.979 | 0.985 | 0.997 | 0.862 |
| `{'C': 10.0}` | 0.986 | 0.988 | 1.000 | 0.859 |

**`mnb-text-20261202-c8510ff-ml5-scv`**: selected `{'alpha': 1.0, 'tfidf.min_df': 3}` by `source_cv_macro_f1` (source_cv)

| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 | source-CV macro-F1 (train) |
|---|---|---|---|---|
| `{'alpha': 0.003, 'tfidf.min_df': 3}` | 0.971 | 0.979 | 0.989 | 0.845 |
| `{'alpha': 0.01, 'tfidf.min_df': 3}` | 0.970 | 0.979 | 0.988 | 0.848 |
| `{'alpha': 0.03, 'tfidf.min_df': 3}` | 0.970 | 0.979 | 0.987 | 0.864 |
| `{'alpha': 0.1, 'tfidf.min_df': 3}` | 0.967 | 0.978 | 0.986 | 0.869 |
| `{'alpha': 0.3, 'tfidf.min_df': 3}` | 0.954 | 0.977 | 0.985 | 0.884 |
| `{'alpha': 1.0, 'tfidf.min_df': 3}` | 0.938 | 0.973 | 0.981 | 0.884 |
| `{'alpha': 0.003, 'tfidf.min_df': 20}` | 0.937 | 0.966 | 0.977 | 0.864 |
| `{'alpha': 0.01, 'tfidf.min_df': 20}` | 0.937 | 0.965 | 0.976 | 0.865 |
| `{'alpha': 0.03, 'tfidf.min_df': 20}` | 0.935 | 0.965 | 0.975 | 0.865 |
| `{'alpha': 0.1, 'tfidf.min_df': 20}` | 0.927 | 0.964 | 0.974 | 0.866 |
| `{'alpha': 0.3, 'tfidf.min_df': 20}` | 0.922 | 0.963 | 0.973 | 0.868 |
| `{'alpha': 1.0, 'tfidf.min_df': 20}` | 0.900 | 0.962 | 0.970 | 0.870 |
