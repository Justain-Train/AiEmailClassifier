import { useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { formatInt } from "@/lib/format";
import {
  SIZE_METRIC_TEXT,
  type SizeMetric,
  type SizeSeries,
  sizeChartRows,
  sizeDomain,
  trainingSizeSeries,
} from "@/lib/analysis";

const METRICS: SizeMetric[] = [
  "macro_f1",
  "spam_recall",
  "spam_recall_at_fpr_1pct",
  "train_macro_f1",
];

function SizeTooltip({
  active,
  label,
  series,
}: {
  active?: boolean;
  label?: number;
  series: SizeSeries[];
}) {
  if (!active || label === undefined) return null;
  return (
    <div className="rounded-lg border border-line-strong bg-panel-2 px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium">{label}% of train</div>
      {series.map((s) => {
        const p = s.points.find((q) => Math.round(q.fraction * 100) === Math.round(label));
        if (!p) return null;
        return (
          <div key={s.name} className="flex items-center gap-2">
            <span className="size-2 rounded-full" style={{ background: s.color }} />
            <span className="text-text-2">{s.name}</span>
            <span className="tabular ml-auto pl-3">
              {p.mean.toFixed(4)}
              {p.std > 0 && <span className="text-text-3"> ± {p.std.toFixed(4)}</span>}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** Learning curves: val_sel score vs share of train, mean ± std over seeds (ML.md §7.2). */
export function TrainingSizeChart({ doc }: { doc: Record<string, unknown> }) {
  const [metric, setMetric] = useState<SizeMetric>("macro_f1");
  const series = trainingSizeSeries(doc, metric);
  const rows = sizeChartRows(series);
  const fractions = rows.map((r) => r.fraction as number);

  return (
    <div className="flex flex-col gap-4" data-testid="training-size">
      <SegmentedControl<SizeMetric>
        size="sm"
        aria-label="Metric"
        value={metric}
        onChange={setMetric}
        options={METRICS.map((m) => ({ value: m, label: SIZE_METRIC_TEXT[m] }))}
      />
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-2" aria-label="Legend">
        {series.map((s) => (
          <li key={s.name} className="flex items-center gap-1.5">
            <span className="h-0.5 w-3 rounded-full" style={{ background: s.color }} />
            {s.name}
          </li>
        ))}
      </ul>
      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
            <CartesianGrid stroke="var(--line)" vertical={false} />
            <XAxis
              dataKey="fraction"
              type="number"
              domain={[0, 100]}
              ticks={fractions}
              tickFormatter={(v: number) => `${v}%`}
              stroke="var(--text-3)"
              tick={{ fontSize: 11 }}
              tickLine={false}
            />
            <YAxis
              domain={sizeDomain(series)}
              tickFormatter={(v: number) => v.toFixed(2)}
              stroke="var(--text-3)"
              tick={{ fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              width={44}
            />
            <Tooltip
              content={<SizeTooltip series={series} />}
              cursor={{ stroke: "var(--line-strong)" }}
            />
            {series.map((s) => (
              <Area
                key={`${s.name}-band`}
                dataKey={`${s.name}__band`}
                stroke="none"
                fill={s.color}
                fillOpacity={0.14}
                isAnimationActive={false}
                activeDot={false}
              />
            ))}
            {series.map((s) => (
              <Line
                key={s.name}
                dataKey={s.name}
                name={s.name}
                stroke={s.color}
                strokeWidth={2}
                dot={{ r: 4, strokeWidth: 2, stroke: "var(--panel)", fill: s.color }}
                activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--panel)" }}
                isAnimationActive={false}
              />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <details>
        <summary className="cursor-pointer text-xs text-text-3">Show as table</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="training-size-table">
            <thead>
              <tr className="border-b border-line text-xs text-text-3">
                <th className="py-2 pr-3 font-medium">Model</th>
                <th className="px-2 py-2 text-right font-medium">Train %</th>
                <th className="px-2 py-2 text-right font-medium">n train</th>
                <th className="px-2 py-2 text-right font-medium">{SIZE_METRIC_TEXT[metric]}</th>
                <th className="px-2 py-2 text-right font-medium">± std</th>
                <th className="px-2 py-2 text-right font-medium">Seeds</th>
              </tr>
            </thead>
            <tbody>
              {series.flatMap((s) =>
                s.points.map((p) => (
                  <tr
                    key={`${s.name}-${p.fraction}`}
                    className="border-b border-line/60 last:border-0"
                  >
                    <td className="py-1.5 pr-3">{s.name}</td>
                    <td className="tabular px-2 py-1.5 text-right">
                      {Math.round(p.fraction * 100)}%
                    </td>
                    <td className="tabular px-2 py-1.5 text-right">
                      {p.nTrain === null ? "—" : formatInt(Math.round(p.nTrain))}
                    </td>
                    <td className="tabular px-2 py-1.5 text-right">{p.mean.toFixed(4)}</td>
                    <td className="tabular px-2 py-1.5 text-right">{p.std.toFixed(4)}</td>
                    <td className="tabular px-2 py-1.5 text-right">{p.nSeeds ?? "—"}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </details>
      <p className="text-xs text-text-3">
        Each model keeps its ML-5 hyperparameters and is refit (vocabulary included) on stratified
        subsamples of train, then scored on all of val_sel. Bands show ±1 std over 3 seeds; logistic
        regression and naive Bayes run one seed at 100%, where every seed gives the same model. The
        y-axis is zoomed. The RF metadata model is scored on emails with a sender only.
      </p>
    </div>
  );
}
