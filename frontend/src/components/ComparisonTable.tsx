import { useState } from "react";
import {
  type ComparisonRow,
  defaultDir,
  SELECTION_LABEL,
  type SortKey,
  sortRows,
} from "@/lib/comparison";

type Column = { key: SortKey; label: string; title: string; digits?: number; heldOut?: boolean };

const COLUMNS: Column[] = [
  { key: "spamPrecision", label: "Spam P", title: "Spam precision on val_sel" },
  { key: "spamRecall", label: "Spam R", title: "Spam recall on val_sel" },
  { key: "spamF1", label: "Spam F1", title: "Spam F1 on val_sel" },
  { key: "legitF1", label: "Legit F1", title: "Legitimate F1 on val_sel" },
  { key: "macroF1", label: "Macro-F1", title: "Macro-F1 on val_sel" },
  { key: "rocAuc", label: "ROC-AUC", title: "ROC-AUC on val_sel" },
  { key: "recallAtFpr1", label: "R@1%FPR", title: "Spam recall at FPR ≤ 1% (PRD D-3)" },
  { key: "latencyP95", label: "p95 ms", title: "predict() latency p95, CPU", digits: 1 },
  {
    key: "heldOutMacroF1",
    label: "Held-out macro-F1",
    title: "Each email scored by a model that never saw its dataset",
    heldOut: true,
  },
  {
    key: "heldOutSpamF1",
    label: "Held-out spam F1",
    title: "Spam F1 when the email's dataset was held out of training",
    heldOut: true,
  },
];

function fmt(v: number | null, digits = 3): string {
  return v === null ? "—" : v.toFixed(digits);
}

/** Sortable model comparison (DASHBOARD.md §3.4). The served model's row is highlighted. */
export function ComparisonTable({ rows }: { rows: ComparisonRow[] }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({
    key: "heldOutMacroF1",
    dir: "desc",
  });
  const sorted = sortRows(rows, sort.key, sort.dir);
  const onSort = (key: SortKey) =>
    setSort((s) =>
      s.key === key
        ? { key, dir: s.dir === "desc" ? "asc" : "desc" }
        : { key, dir: defaultDir(key) },
    );

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm" data-testid="comparison-table">
        <thead>
          <tr className="border-b border-line text-xs text-text-3">
            <th className="py-2.5 pr-3 font-medium">Model</th>
            {COLUMNS.map((c) => {
              const active = sort.key === c.key;
              return (
                <th
                  key={c.key}
                  className={`px-2 py-2.5 text-right font-medium ${c.heldOut ? "bg-accent/5" : ""}`}
                  title={c.title}
                  aria-sort={active ? (sort.dir === "desc" ? "descending" : "ascending") : "none"}
                >
                  <button
                    type="button"
                    className="pressable inline-flex items-center gap-1 whitespace-nowrap hover:text-text"
                    onClick={() => onSort(c.key)}
                    aria-label={`Sort by ${c.label}`}
                  >
                    {c.label}
                    <span
                      aria-hidden="true"
                      className={active ? "text-accent-2" : "text-text-3/50"}
                    >
                      {active ? (sort.dir === "desc" ? "↓" : "↑") : "↕"}
                    </span>
                  </button>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr
              key={r.modelVersion}
              className={`border-b border-line/60 last:border-0 ${r.served ? "bg-accent/10" : ""}`}
              data-served={r.served || undefined}
            >
              <td className="py-2.5 pr-3 align-top">
                <div className="flex items-center gap-2 font-medium">
                  {r.family} · {r.featureSet}
                  {r.served && (
                    <span className="rounded-full bg-accent/20 px-1.5 py-0.5 text-[10px] text-accent-2">
                      Served
                    </span>
                  )}
                </div>
                <div className="text-xs text-text-3">
                  {r.selection ? SELECTION_LABEL[r.selection] : "baseline"}
                  {r.senderSubset && " · emails with a sender only"}
                </div>
                <div className="font-mono text-[10px] text-text-3">{r.modelVersion}</div>
              </td>
              {COLUMNS.map((c) => (
                <td
                  key={c.key}
                  className={`tabular px-2 py-2.5 text-right align-top ${c.heldOut ? "bg-accent/5 font-medium" : ""}`}
                >
                  {fmt(r[c.key], c.digits)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-xs text-text-3">
        All scores are on the validation split (val_sel); the locked test split is not used.
        Held-out columns score each email with a model that never saw its dataset, the estimate for
        mail from a new source. Rows tuned on emails with a sender only are not directly comparable.
      </p>
    </div>
  );
}
