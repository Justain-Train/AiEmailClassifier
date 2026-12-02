# Feature analysis (ML-9)

_Generated from `artifacts/metrics/feature_analysis.json` (2026-12-02T21:43:30.296528+00:00). Do not edit by hand. Everything is on train / val_cal / val_sel; the test split is not used._

## LR coefficients: `logreg-text-20261202-c8510ff-ml5-scv`

| toward spam | weight | toward legitimate | weight |
|---|---|---|---|
| `your` | 11.178 | `wrote` | -9.035 |
| `you` | 6.016 | `the` | -8.203 |
| `love` | 5.852 | `thanks` | -7.549 |
| `our` | 5.604 | `on` | -6.677 |
| `here` | 4.800 | `[link] date` | -6.536 |
| `money` | 4.547 | `pm` | -6.320 |
| `account` | 4.496 | `date` | -5.611 |
| `life` | 4.438 | `to` | -4.496 |
| `watches` | 4.148 | `re` | -4.488 |
| `her` | 4.017 | `university` | -4.349 |
| `men` | 3.959 | `python` | -4.136 |
| `[link]` | 3.462 | `that` | -4.101 |
| `your account` | 3.397 | `list` | -4.092 |
| `man` | 3.335 | `at` | -3.977 |
| `watch` | 3.302 | `attached` | -3.880 |
| `replica` | 3.213 | `perl` | -3.858 |
| `viagra` | 3.178 | `subject` | -3.660 |
| `for you` | 3.146 | `gas` | -3.567 |
| `click` | 3.137 | `meeting` | -3.484 |
| `health` | 3.104 | `hpl` | -3.462 |
| `remove` | 3.100 | `if` | -3.449 |
| `sex` | 3.055 | `but` | -3.441 |
| `investment` | 2.932 | `for` | -3.437 |
| `bank` | 2.906 | `doc` | -3.353 |
| `best` | 2.885 | `am` | -3.343 |
| `quality` | 2.875 | `would` | -3.318 |
| `no` | 2.865 | `please` | -3.259 |
| `you will` | 2.848 | `energy` | -3.160 |
| `online` | 2.844 | `conference` | -3.135 |
| `phone mobile` | 2.823 | `group` | -3.112 |

## LR coefficients: `logreg-combined-20261202-c8510ff-ml5-scv`

| toward spam | weight | toward legitimate | weight |
|---|---|---|---|
| `your` | 12.573 | `wrote` | -11.632 |
| `you` | 7.250 | `thanks` | -10.134 |
| `love` | 6.617 | `the` | -9.726 |
| `[link]` | 6.552 | `on` | -7.722 |
| `our` | 6.285 | `[link] date` | -7.588 |
| `life` | 5.711 | `pm` | -7.394 |
| `account` | 5.473 | `date` | -6.506 |
| `here` | 5.355 | `num_urls_log` | -6.243 |
| `her` | 5.190 | `to` | -5.511 |
| `money_terms` | 5.139 | `university` | -5.350 |
| `your account` | 5.075 | `attached` | -4.978 |
| `men` | 5.049 | `doc` | -4.906 |
| `watches` | 4.810 | `perl` | -4.777 |
| `remove` | 4.454 | `congratulations` | -4.599 |
| `money` | 4.443 | `for` | -4.587 |
| `man` | 4.441 | `that` | -4.580 |
| `exclamation_log` | 4.284 | `re` | -4.578 |
| `health` | 4.124 | `gas` | -4.577 |
| `online` | 4.099 | `energy` | -4.474 |
| `phone mobile` | 4.049 | `hpl` | -4.332 |
| `mobile email` | 4.024 | `meeting` | -4.269 |
| `watch` | 4.014 | `monday` | -4.222 |
| `software` | 3.943 | `at` | -4.181 |
| `viagra` | 3.868 | `list` | -4.145 |
| `meds` | 3.786 | `please` | -4.037 |
| `sex` | 3.772 | `employees` | -4.012 |
| `investment` | 3.759 | `subject` | -3.925 |
| `no` | 3.745 | `would` | -3.924 |
| `best` | 3.617 | `tony` | -3.924 |
| `replica` | 3.614 | `am` | -3.878 |

Structured features (all 18, by |weight|):

| feature | group | weight |
|---|---|---|
| num_urls_log | url | -6.243 |
| money_terms | lexicon | +5.139 |
| exclamation_log | structure | +4.284 |
| max_subdomains | url | -3.843 |
| body_len_log | structure | -2.868 |
| currency_log | structure | -2.311 |
| urgency_terms | lexicon | +2.013 |
| max_url_len_log | url | -1.676 |
| has_plain_http_url | url | +1.513 |
| has_ip_url | url | +1.384 |
| sender_local_digits | sender | +1.232 |
| sender_freemail | sender | -0.850 |
| has_shortener_url | url | -0.694 |
| credential_terms | lexicon | +0.603 |
| uppercase_ratio | structure | +0.437 |
| has_at_url | url | +0.259 |
| sender_display_mismatch | sender | +0.240 |
| has_html | structure | +0.000 |

## RF permutation importance: `random_forest-metadata-20261202-c8510ff-ml5`

Drop in macro-F1 on 3,690 val_sel emails with a sender when one feature is shuffled (5 repeats). Baseline macro-F1 0.9538 (uncalibrated RF, threshold 0.5).

| feature | group | permutation Δ (mean ± std) | impurity |
|---|---|---|---|
| body_len_log | structure | 0.2283 ± 0.0049 | 0.2847 |
| uppercase_ratio | structure | 0.1212 ± 0.0037 | 0.1685 |
| max_url_len_log | url | 0.0896 ± 0.0030 | 0.1546 |
| money_terms | lexicon | 0.0503 ± 0.0016 | 0.0591 |
| exclamation_log | structure | 0.0476 ± 0.0023 | 0.0502 |
| max_subdomains | url | 0.0348 ± 0.0030 | 0.0570 |
| has_at_url | url | 0.0198 ± 0.0010 | 0.0250 |
| sender_freemail | sender | 0.0167 ± 0.0004 | 0.0194 |
| currency_log | structure | 0.0148 ± 0.0006 | 0.0200 |
| sender_local_digits | sender | 0.0139 ± 0.0009 | 0.0387 |
| num_urls_log | url | 0.0132 ± 0.0019 | 0.0635 |
| urgency_terms | lexicon | 0.0121 ± 0.0006 | 0.0247 |
| has_plain_http_url | url | 0.0105 ± 0.0013 | 0.0142 |
| credential_terms | lexicon | 0.0065 ± 0.0012 | 0.0145 |
| sender_display_mismatch | sender | 0.0018 ± 0.0006 | 0.0032 |
| has_ip_url | url | 0.0007 ± 0.0001 | 0.0023 |
| has_shortener_url | url | 0.0003 ± 0.0000 | 0.0003 |
| has_html | structure | 0.0000 ± 0.0000 | 0.0000 |

## Ablation: `logreg-combined-20261202-c8510ff-ml5-scv`

Baseline on val_sel: macro-F1 0.9858, spam recall 0.9909.

| dropped | n features | macro-F1 | Δ macro-F1 | spam recall | Δ spam recall |
|---|---|---|---|---|---|
| url | 7 | 0.9858 | +0.0000 | 0.9897 | -0.0013 |
| sender | 3 | 0.9863 | +0.0005 | 0.9912 | +0.0003 |
| structure | 5 | 0.9858 | +0.0000 | 0.9903 | -0.0006 |
| lexicon | 3 | 0.9863 | +0.0005 | 0.9909 | +0.0000 |
| all structured | 18 | 0.9861 | +0.0003 | 0.9912 | +0.0003 |

## Ablation: `random_forest-metadata-20261202-c8510ff-ml5`

Baseline on val_sel: macro-F1 0.9513, spam recall 0.9530.

| dropped | n features | macro-F1 | Δ macro-F1 | spam recall | Δ spam recall |
|---|---|---|---|---|---|
| url | 7 | 0.9213 | -0.0300 | 0.9243 | -0.0288 |
| sender | 3 | 0.9444 | -0.0069 | 0.9482 | -0.0048 |
| structure | 5 | 0.8568 | -0.0945 | 0.9497 | -0.0034 |
| lexicon | 3 | 0.9224 | -0.0289 | 0.9276 | -0.0254 |

Figures: `ml/reports/figures/feature_lr_coefficients.png`, `ml/reports/figures/feature_rf_permutation.png`, `ml/reports/figures/feature_ablation.png`.
