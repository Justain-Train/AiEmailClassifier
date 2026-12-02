import type { Label } from "@/api/types";
import { formatPct } from "@/lib/format";

export function ConfidenceBar({
  value,
  label,
  wide,
}: {
  value: number | null;
  label: Label | null;
  wide?: boolean;
}) {
  if (value === null) return <span className="text-text-3">—</span>;
  const color = label === "spam" ? "var(--spam)" : "var(--legit)";
  return (
    <div className="flex items-center gap-2" title={`ML confidence ${formatPct(value)}`}>
      <div className={`h-1.5 overflow-hidden rounded-full bg-line ${wide ? "w-40" : "w-14"}`}>
        <div
          className="h-full rounded-full"
          style={{ width: `${Math.round(value * 100)}%`, background: color }}
        />
      </div>
      <span className="tabular text-xs text-text-2">{formatPct(value, { digits: 0 })}</span>
    </div>
  );
}
