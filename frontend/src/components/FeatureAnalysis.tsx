import { useState } from "react";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { formatInt } from "@/lib/format";
import { barShare, type FeatureAnalysisView, type Weighted } from "@/lib/analysis";

const TOP = 20;

function WeightBars({ title, rows, color }: { title: string; rows: Weighted[]; color: string }) {
  const all = rows.map((r) => r.weight);
  return (
    <div>
      <h4 className="mb-2 text-xs font-medium text-text-2">{title}</h4>
      <ul className="flex flex-col gap-1">
        {rows.map((r) => (
          <li
            key={r.name}
            className="grid grid-cols-[minmax(0,140px)_1fr_52px] items-center gap-2 text-xs"
            title={`${r.display} (${r.group}): ${r.weight.toFixed(4)}`}
          >
            <span className="truncate font-mono text-text-2">{r.display}</span>
            <span className="h-2 rounded-r-[4px] bg-line/40">
              <span
                className="block h-full rounded-r-[4px]"
                style={{ width: `${barShare(r.weight, all) * 100}%`, background: color }}
              />
            </span>
            <span className="tabular text-right">{r.weight.toFixed(2)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const signed = (v: number | null, digits = 4) =>
  v === null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(digits)}`;

/** LR coefficients, RF permutation importance and group ablations (ML.md §8). */
export function FeatureAnalysis({ view }: { view: FeatureAnalysisView }) {
  const [modelIdx, setModelIdx] = useState("0");
  const coef = view.coefficients[Number(modelIdx)] ?? view.coefficients[0];
  const perm = view.permutation;
  const permAll = perm?.rows.map((r) => r.mean) ?? [];

  return (
    <div className="flex flex-col gap-6">
      {coef && (
        <section data-testid="feature-coefficients">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-medium">Logistic regression: strongest weights</h3>
            {view.coefficients.length > 1 && (
              <SegmentedControl
                size="sm"
                aria-label="Model"
                value={modelIdx}
                onChange={setModelIdx}
                options={view.coefficients.map((c, i) => ({
                  value: String(i),
                  label: c.featureSet === "text" ? "Served (text)" : `LR ${c.featureSet}`,
                }))}
              />
            )}
          </div>
          <p className="mb-3 font-mono text-[11px] text-text-3">{coef.modelVersion}</p>
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <WeightBars title="Toward spam" rows={coef.spam.slice(0, TOP)} color="var(--spam)" />
            <WeightBars
              title="Toward legitimate"
              rows={coef.legitimate.slice(0, TOP)}
              color="var(--legit)"
            />
          </div>
          {coef.structured.length > 0 && (
            <details className="mt-3">
              <summary className="cursor-pointer text-xs text-text-3">
                Structured features in this model ({coef.structured.length})
              </summary>
              <table className="mt-2 w-full text-sm">
                <tbody>
                  {coef.structured.map((r) => (
                    <tr key={r.name} className="border-b border-line/60 last:border-0">
                      <td className="py-1 pr-3 font-mono text-xs">{r.display}</td>
                      <td className="py-1 pr-3 text-xs text-text-3">{r.group}</td>
                      <td className="tabular py-1 text-right">
                        {signed(r.weight, 3)}{" "}
                        <span className="text-xs text-text-3">
                          {r.weight > 0 ? "→ spam" : r.weight < 0 ? "→ legit" : ""}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          )}
          <p className="mt-3 text-xs text-text-3">
            Positive weights push toward spam, negative toward legitimate. Tokens are TF-IDF values
            and structured features are scaled to 0–1, so weights are per unit of each feature, not
            shares of a decision. [link] and [email address] stand for stripped URLs and addresses.
          </p>
        </section>
      )}

      {perm && (
        <section data-testid="feature-permutation">
          <h3 className="mb-1 text-sm font-medium">
            Random forest (metadata): permutation importance
          </h3>
          <p className="mb-3 text-xs text-text-3">
            Drop in macro-F1 when one feature is shuffled, on{" "}
            {perm.nRows === null ? "—" : formatInt(perm.nRows)} val_sel emails with a sender (
            {perm.nRepeats ?? "—"} repeats; baseline {perm.baselineMacroF1?.toFixed(4) ?? "—"}).
          </p>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-text-3">
                <th className="py-2 pr-3 text-left font-medium">Feature</th>
                <th className="py-2 pr-3 text-left font-medium">Group</th>
                <th className="w-[40%] py-2 pr-3 font-medium" aria-label="Bar" />
                <th className="py-2 pr-3 text-right font-medium">Δ macro-F1</th>
                <th className="py-2 text-right font-medium" title="Mean decrease in impurity">
                  Impurity
                </th>
              </tr>
            </thead>
            <tbody>
              {perm.rows.map((r) => (
                <tr key={r.display} className="border-b border-line/60 last:border-0">
                  <td className="py-1.5 pr-3 font-mono text-xs">{r.display}</td>
                  <td className="py-1.5 pr-3 text-xs text-text-3">{r.group}</td>
                  <td className="py-1.5 pr-3">
                    <span className="block h-2 rounded-r-[4px] bg-line/40">
                      <span
                        className="block h-full rounded-r-[4px] bg-accent"
                        style={{ width: `${r.mean > 0 ? barShare(r.mean, permAll) * 100 : 0}%` }}
                      />
                    </span>
                  </td>
                  <td className="tabular py-1.5 pr-3 text-right">
                    {r.mean.toFixed(4)}
                    <span className="text-xs text-text-3"> ± {r.std.toFixed(4)}</span>
                  </td>
                  <td className="tabular py-1.5 text-right text-text-2">
                    {r.impurity?.toFixed(3) ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {view.ablation.length > 0 && (
        <section data-testid="feature-ablation">
          <h3 className="mb-1 text-sm font-medium">Ablation: drop one feature group</h3>
          <p className="mb-3 text-xs text-text-3">
            The whole pipeline is refit without the group; Δ is the change on val_sel. Negative =
            the group was helping.
          </p>
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {view.ablation.map((a) => (
              <div key={a.name}>
                <div className="mb-1 text-xs font-medium">{a.name}</div>
                <div className="mb-2 text-[11px] text-text-3">
                  baseline macro-F1 {a.baselineMacroF1?.toFixed(4) ?? "—"} · spam recall{" "}
                  {a.baselineSpamRecall?.toFixed(4) ?? "—"}
                </div>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-xs text-text-3">
                      <th className="py-1.5 pr-3 text-left font-medium">Dropped</th>
                      <th className="py-1.5 pr-3 text-right font-medium">Features</th>
                      <th className="py-1.5 pr-3 text-right font-medium">Δ macro-F1</th>
                      <th className="py-1.5 text-right font-medium">Δ spam recall</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.drops.map((r) => (
                      <tr key={r.dropped} className="border-b border-line/60 last:border-0">
                        <td className="py-1.5 pr-3">{r.dropped}</td>
                        <td className="tabular py-1.5 pr-3 text-right">{r.nFeatures ?? "—"}</td>
                        <td className="tabular py-1.5 pr-3 text-right">{signed(r.deltaMacroF1)}</td>
                        <td className="tabular py-1.5 text-right">{signed(r.deltaSpamRecall)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
