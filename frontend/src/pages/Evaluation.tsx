import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { useMetrics, useModel } from "@/api/hooks";
import type { MetricsReport } from "@/api/types";
import { Panel } from "@/components/Panel";
import { ErrorState } from "@/components/ErrorState";
import { MockBadge } from "@/components/Badges";
import { ComparisonTable } from "@/components/ComparisonTable";
import { ErrorAnalysis } from "@/components/ErrorAnalysis";
import { FeatureAnalysis } from "@/components/FeatureAnalysis";
import { TrainingSizeChart } from "@/components/TrainingSizeChart";
import { featureAnalysisView, trainingSizeSeries } from "@/lib/analysis";
import { TestReport } from "@/components/TestReport";
import { errorAnalysisView, testReportView } from "@/lib/evaluation";
import { comparisonRows } from "@/lib/comparison";
import { flatRows } from "@/lib/metrics";
import { isPlaceholder } from "@/lib/overview";

const SECTIONS: { key: keyof MetricsReport; title: string; text: string }[] = [
  {
    key: "test_report",
    title: "Final test report",
    text: "The served model on the locked test split, read once by ml.scripts.final_test (ML.md §7.4).",
  },
  {
    key: "model_comparison",
    title: "Model comparison",
    text: "Every model × feature set at 100% of train (ML.md §7.1).",
  },
  {
    key: "training_size",
    title: "Training size",
    text: "Validation scores vs. share of the training split, 3 seeds (ML.md §7.2).",
  },
  {
    key: "feature_analysis",
    title: "Feature analysis",
    text: "Which features drive the models: LR weights, RF permutation importance, ablations (ML.md §8).",
  },
  {
    key: "error_analysis",
    title: "Error analysis",
    text: "False positives and false negatives from the final test, categorised (ML.md §9).",
  },
];

export function Evaluation() {
  const metrics = useMetrics();
  const model = useModel();
  if (metrics.isError)
    return <ErrorState error={metrics.error} onRetry={() => void metrics.refetch()} />;
  const mock = isPlaceholder(metrics.data);
  return (
    <div className="mx-auto flex max-w-[1100px] flex-col gap-5">
      <div className="enter">
        <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
          Model evaluation {mock && <MockBadge />}
        </h1>
        <p className="mt-1 text-sm text-text-2">
          Served model:{" "}
          <span className="font-mono text-xs">{model.data?.model_version ?? "—"}</span>. Sections
          fill in as the ML experiments write their reports.
        </p>
      </div>
      {metrics.isPending
        ? Array.from({ length: 3 }, (_, i) => <Skeleton key={i} height={120} radius={14} />)
        : SECTIONS.map((s) => {
            const data = metrics.data[s.key];
            const served = model.data?.model_version;
            const rows = s.key === "model_comparison" && !mock ? comparisonRows(data, served) : [];
            const test = s.key === "test_report" && !mock ? testReportView(data) : null;
            const errors = s.key === "error_analysis" && !mock ? errorAnalysisView(data) : null;
            const sizeDoc =
              s.key === "training_size" && !mock && trainingSizeSeries(data, "macro_f1").length
                ? data
                : null;
            const features =
              s.key === "feature_analysis" && !mock ? featureAnalysisView(data) : null;
            return (
              <Panel key={s.key} title={s.title} description={s.text} testId={`eval-${s.key}`}>
                {rows.length > 0 ? (
                  <ComparisonTable rows={rows} />
                ) : test ? (
                  <TestReport view={test} servedVersion={served} />
                ) : errors ? (
                  <ErrorAnalysis view={errors} />
                ) : sizeDoc ? (
                  <TrainingSizeChart doc={sizeDoc} />
                ) : features ? (
                  <FeatureAnalysis view={features} />
                ) : data ? (
                  <table className="w-full text-sm">
                    <tbody>
                      {flatRows(data).map((r) => (
                        <tr key={r.key} className="border-b border-line/60 last:border-0">
                          <td className="py-1.5 pr-4 font-mono text-xs text-text-2">{r.key}</td>
                          <td className="tabular py-1.5">{r.value}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <EmptyState
                    bare
                    title="Not yet available"
                    text="Not yet measured. This appears once the ML run writes its report."
                  />
                )}
              </Panel>
            );
          })}
    </div>
  );
}
