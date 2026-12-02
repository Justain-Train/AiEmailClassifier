import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { useMetrics, useModel } from "@/api/hooks";
import type { MetricsReport } from "@/api/types";
import { Panel } from "@/components/Panel";
import { ErrorState } from "@/components/ErrorState";
import { MockBadge } from "@/components/Badges";
import { flatRows } from "@/lib/metrics";
import { isPlaceholder } from "@/lib/overview";

const SECTIONS: { key: keyof MetricsReport; title: string; text: string }[] = [
  {
    key: "test_report",
    title: "Final test report",
    text: "Written once by ml.scripts.final_test after model selection (ML.md §7.4).",
  },
  {
    key: "model_comparison",
    title: "Model comparison",
    text: "Every model × feature set at 100% of train (ML.md §7.1).",
  },
  {
    key: "training_size",
    title: "Training size",
    text: "Macro-F1 and spam recall vs. training fraction (ML.md §7.2).",
  },
  {
    key: "feature_analysis",
    title: "Feature analysis",
    text: "Top features per class and ablations (ML.md §8).",
  },
  {
    key: "error_analysis",
    title: "Error analysis",
    text: "Categorised false positives and false negatives (ML.md §9).",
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
            return (
              <Panel key={s.key} title={s.title} description={s.text} testId={`eval-${s.key}`}>
                {data ? (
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
