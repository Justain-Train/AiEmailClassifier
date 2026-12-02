import { formatInt, formatPct } from "@/lib/format";
import { share } from "@/lib/activity";

export type DistRow = { key: string; label: string; value: number; color: string };

/** Horizontal share bars for a small categorical distribution. */
export function Distribution({ rows }: { rows: DistRow[] }) {
  const total = rows.reduce((a, r) => a + r.value, 0);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex h-2 overflow-hidden rounded-full bg-line" aria-hidden="true">
        {rows.map((r) => (
          <span
            key={r.key}
            style={{ width: `${(share(r.value, total) ?? 0) * 100}%`, background: r.color }}
          />
        ))}
      </div>
      <ul className="flex flex-col gap-2">
        {rows.map((r) => (
          <li key={r.key} className="flex items-center justify-between text-sm">
            <span className="flex items-center gap-2 text-text-2">
              <span className="size-2 rounded-full" style={{ background: r.color }} />
              {r.label}
            </span>
            <span className="tabular">
              {formatInt(r.value)}{" "}
              <span className="text-text-3">· {formatPct(share(r.value, total))}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
