import { useState } from "react";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { formatInt } from "@/lib/format";
import {
  type ErrorAnalysisView,
  type ErrorFilter,
  type ErrorKind,
  filterErrors,
  KIND_TEXT,
} from "@/lib/evaluation";

function Counts({ title, rows }: { title: string; rows: { key: string; value: number }[] }) {
  return (
    <div>
      <div className="mb-1 text-[11px] text-text-3">{title}</div>
      <ul className="flex flex-col gap-0.5 text-xs">
        {rows.map((r) => (
          <li key={r.key} className="flex justify-between gap-3">
            <span className="text-text-2">{r.key}</span>
            <span className="tabular">{formatInt(r.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Sampled false positives / negatives from the final test (DASHBOARD.md §3.4, ML.md §9). */
export function ErrorAnalysis({ view }: { view: ErrorAnalysisView }) {
  const [kind, setKind] = useState<ErrorFilter>("all");
  const [category, setCategory] = useState("");
  const items = filterErrors(view.items, kind, category);
  const categories = [...new Set(view.items.map((i) => i.category))].sort();
  const kinds: ErrorKind[] = ["false_positive", "false_negative"];

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {kinds.map((k) => {
          const s = view.summary[k];
          return (
            <div
              key={k}
              className="rounded-lg border border-line/60 p-3"
              data-testid={`errors-${k}`}
            >
              <div className="mb-2 flex items-baseline justify-between">
                <span className="text-sm font-medium">{KIND_TEXT[k]}s</span>
                <span className="tabular text-lg font-semibold">
                  {s.count === null ? "—" : formatInt(s.count)}
                </span>
              </div>
              <p className="mb-2 text-[11px] text-text-3">
                {k === "false_positive"
                  ? "Legitimate mail predicted spam (hides real mail)."
                  : "Spam predicted legitimate (lets unwanted mail through)."}
              </p>
              <div className="grid grid-cols-2 gap-4">
                <Counts title="By category" rows={s.byCategory} />
                <Counts title="By source" rows={s.bySource} />
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <SegmentedControl<ErrorFilter>
          size="sm"
          aria-label="Error type"
          value={kind}
          onChange={setKind}
          options={[
            { value: "all", label: "All" },
            { value: "false_positive", label: "False positives" },
            { value: "false_negative", label: "False negatives" },
          ]}
        />
        <select
          aria-label="Category"
          className="rounded-md border border-line bg-panel-2 px-2 py-1 text-sm"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <span className="text-xs text-text-3">
          {items.length} sampled email{items.length === 1 ? "" : "s"}, most confident mistakes first
        </span>
      </div>

      <ul className="flex flex-col divide-y divide-line/60" data-testid="error-items">
        {items.map((i) => (
          <li key={`${i.kind}-${i.id}`} className="py-2.5">
            <details>
              <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                    i.kind === "false_positive"
                      ? "bg-[var(--aui-warning-soft)] text-[var(--aui-warning)]"
                      : "bg-[var(--aui-danger-soft)] text-[var(--aui-danger)]"
                  }`}
                >
                  {i.kind === "false_positive" ? "FP" : "FN"}
                </span>
                <span className="min-w-0 flex-1 truncate">{i.subject || "(no subject)"}</span>
                <span className="text-xs text-text-3">{i.category}</span>
                <span className="text-xs text-text-3">{i.source}</span>
                <span className="tabular text-xs" title={`P(spam) ${i.pSpam?.toFixed(3) ?? "—"}`}>
                  {i.predLabel} @ {i.confidence === null ? "—" : i.confidence.toFixed(2)}
                </span>
              </summary>
              {/* Plain text only: email content is untrusted (ARCHITECTURE.md). */}
              <p className="mt-2 whitespace-pre-wrap break-words rounded-md bg-panel-2 p-3 text-xs text-text-2">
                {i.text || "(empty body)"}
              </p>
            </details>
          </li>
        ))}
      </ul>

      <p className="text-xs text-text-3">
        Up to {view.maxPerKind ?? "—"} of each error type are sampled with a fixed seed; counts
        above cover every error. Body text is truncated to 500 characters.
        {view.categoryMethod === "rules" &&
          " Categories come from simple rules (length, links, script, marketing words), not a manual review."}
      </p>
    </div>
  );
}
