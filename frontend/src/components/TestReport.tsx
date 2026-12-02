import { formatDateTime, formatInt, formatPct } from "@/lib/format";
import { rowShare, type TestReportView } from "@/lib/evaluation";

const num = (v: number | null, digits = 3) => (v === null ? "—" : v.toFixed(digits));

function Delta({
  test,
  val,
  higherIsBetter,
}: {
  test: number;
  val: number;
  higherIsBetter: boolean;
}) {
  const d = test - val;
  if (Math.abs(d) < 0.0005) return <span className="text-text-3">±0.000</span>;
  const better = higherIsBetter ? d > 0 : d < 0;
  return (
    <span className={better ? "text-[var(--aui-success)]" : "text-[var(--aui-danger)]"}>
      {d > 0 ? "+" : "−"}
      {Math.abs(d).toFixed(3)}
    </span>
  );
}

function Confusion({ m }: { m: [[number, number], [number, number]] }) {
  const labels = ["Legitimate", "Spam"] as const;
  return (
    <table className="w-full text-sm" data-testid="test-confusion">
      <thead>
        <tr className="text-xs text-text-3">
          <th className="pb-2 text-left font-medium">True ↓ / Predicted →</th>
          {labels.map((l) => (
            <th key={l} className="pb-2 text-right font-medium">
              {l}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {([0, 1] as const).map((r) => (
          <tr key={r} className="border-t border-line/60">
            <td className="py-2 text-text-2">{labels[r]}</td>
            {([0, 1] as const).map((c) => {
              const share = rowShare(m, r, c);
              const correct = r === c;
              return (
                <td
                  key={c}
                  className={`tabular py-2 text-right ${correct ? "" : "bg-[var(--aui-danger-soft)]"}`}
                  style={
                    correct && share !== null
                      ? { background: `rgb(139 124 246 / ${0.06 + share * 0.18})` }
                      : undefined
                  }
                >
                  <div className="font-medium">{formatInt(m[r][c])}</div>
                  <div className="text-[11px] text-text-3">{formatPct(share, { digits: 2 })}</div>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Final test report of the served model (DASHBOARD.md §3.4, ML.md §7.4). */
export function TestReport({
  view,
  servedVersion,
}: {
  view: TestReportView;
  servedVersion: string | null | undefined;
}) {
  const stale = servedVersion && view.modelVersion && servedVersion !== view.modelVersion;
  const r = view.routing;
  return (
    <div className="flex flex-col gap-5">
      <div className="text-xs text-text-3">
        <span className="font-mono text-text-2">{view.modelVersion ?? "—"}</span> ·{" "}
        {view.n === null ? "—" : formatInt(view.n)} test emails (
        {view.nLegit === null ? "—" : formatInt(view.nLegit)} legitimate,{" "}
        {view.nSpam === null ? "—" : formatInt(view.nSpam)} spam) · threshold P(spam) ≥ 0.5
        {view.generatedAt && <> · run {formatDateTime(view.generatedAt)}</>}
      </div>
      {stale && (
        <p
          className="rounded-lg bg-[var(--aui-warning-soft)] px-3 py-2 text-sm text-[var(--aui-warning)]"
          data-testid="test-report-stale"
        >
          This report is for a different model than the one being served ({servedVersion}).
        </p>
      )}

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="test-headline">
        {view.headline.map((h) => (
          <div key={h.key} className="rounded-lg border border-line/60 px-3 py-2.5">
            <dt className="text-[11px] text-text-3">{h.label}</dt>
            <dd className="tabular text-lg font-semibold tracking-tight">{num(h.test)}</dd>
            <dd className="tabular text-[11px] text-text-3">
              val {num(h.validation)}{" "}
              {h.test !== null && h.validation !== null && (
                <Delta test={h.test} val={h.validation} higherIsBetter={h.higherIsBetter} />
              )}
            </dd>
          </div>
        ))}
      </dl>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-medium">Confusion matrix</h3>
          {view.confusion ? <Confusion m={view.confusion} /> : <p className="text-sm">—</p>}
        </div>
        <div>
          <h3 className="mb-2 text-sm font-medium">Agent routing on test</h3>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm" data-testid="test-routing">
            <div>
              <dt className="text-[11px] text-text-3">Sent to agents</dt>
              <dd className="tabular">
                {formatPct(r.routedShare)}{" "}
                <span className="text-text-3">
                  ({r.nRouted === null ? "—" : formatInt(r.nRouted)})
                </span>
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-text-3">Spam that skips the agents</dt>
              <dd className="tabular">
                {formatPct(r.spamSkipRate, { digits: 2 })}{" "}
                <span className="text-text-3">
                  ({r.nSpamSkipped === null ? "—" : formatInt(r.nSpamSkipped)}; target ≤ 0.5%)
                </span>
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-text-3">T_legit</dt>
              <dd className="tabular">{num(r.threshold)}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-text-3">Brier score · predict() p95</dt>
              <dd className="tabular">
                {num(view.brier, 4)} ·{" "}
                {view.latencyP95 === null ? "—" : `${view.latencyP95.toFixed(1)} ms`}
              </dd>
            </div>
          </dl>
          <p className="mt-3 text-xs text-text-3">
            An email skips the agents only when the model says legitimate with P(legit) ≥ T_legit.
            T_legit was set on val_sel for ≤ 0.5% of spam skipping.
          </p>
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-medium">By source dataset</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="test-by-source">
            <thead>
              <tr className="border-b border-line text-xs text-text-3">
                <th className="py-2 pr-3 font-medium">Source</th>
                <th className="px-2 py-2 text-right font-medium">Legit</th>
                <th className="px-2 py-2 text-right font-medium">Spam</th>
                <th className="px-2 py-2 text-right font-medium">Accuracy</th>
                <th className="px-2 py-2 text-right font-medium" title="Legitimate predicted spam">
                  FPR
                </th>
                <th className="px-2 py-2 text-right font-medium" title="Spam predicted legitimate">
                  FNR
                </th>
                <th className="px-2 py-2 text-right font-medium">Errors</th>
              </tr>
            </thead>
            <tbody>
              {view.bySource.map((s) => (
                <tr key={s.source} className="border-b border-line/60 last:border-0">
                  <td className="py-2 pr-3">{s.source}</td>
                  <td className="tabular px-2 py-2 text-right">
                    {s.nLegit === null ? "—" : formatInt(s.nLegit)}
                  </td>
                  <td className="tabular px-2 py-2 text-right">
                    {s.nSpam === null ? "—" : formatInt(s.nSpam)}
                  </td>
                  <td className="tabular px-2 py-2 text-right">{formatPct(s.accuracy)}</td>
                  <td className="tabular px-2 py-2 text-right">{formatPct(s.fpr)}</td>
                  <td className="tabular px-2 py-2 text-right">{formatPct(s.fnr)}</td>
                  <td className="tabular px-2 py-2 text-right">
                    {s.errors === null ? "—" : formatInt(s.errors)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {view.reliability.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-medium">Calibration (reliability)</h3>
          <div className="flex flex-col gap-1.5" data-testid="test-reliability">
            {view.reliability.map((b) => (
              <div
                key={b.low}
                className="grid grid-cols-[88px_1fr_120px] items-center gap-3 text-xs"
              >
                <span className="tabular text-text-3">
                  P(spam) {b.low.toFixed(1)}–{b.high.toFixed(1)}
                </span>
                <div className="relative h-2 rounded-full bg-line" aria-hidden="true">
                  <span
                    className="absolute inset-y-0 left-0 rounded-full bg-accent/70"
                    style={{ width: `${b.observed * 100}%` }}
                  />
                  <span
                    className="absolute -top-0.5 h-3 w-0.5 bg-text"
                    style={{ left: `calc(${b.predicted * 100}% - 1px)` }}
                  />
                </div>
                <span className="tabular text-text-2">
                  {formatPct(b.observed)} spam · n={formatInt(b.n)}
                </span>
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-text-3">
            Bar: share that is actually spam. Tick: mean predicted P(spam). Close together = well
            calibrated.
          </p>
        </div>
      )}

      <p className="text-xs text-text-3">
        The test split was read once by <span className="font-mono">ml.scripts.final_test</span>{" "}
        (logged in test_access_log.jsonl). It comes from the same six datasets as training, so it
        measures in-distribution performance. For mail from a new source, the held-out columns in
        the model comparison below are the better estimate.
        {view.servedPathAgreement !== null &&
          ` Served predict() agreed with the batch scores on ${formatPct(view.servedPathAgreement)} of a 200-email check.`}
      </p>
    </div>
  );
}
