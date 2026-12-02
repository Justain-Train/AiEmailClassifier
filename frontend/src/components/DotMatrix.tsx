import type { Bucket } from "@/lib/activity";

/**
 * Stacked "dot" columns (one column per time bucket): legitimate at the bottom, spam above.
 * Each dot is `perDot` emails, rounded up so a single email still shows.
 */
export function DotMatrix({
  buckets,
  rows = 14,
  formatTick,
}: {
  buckets: Bucket[];
  rows?: number;
  formatTick: (t: number) => string;
}) {
  const max = Math.max(1, ...buckets.map((b) => b.legitimate + b.spam + b.pending));
  const perDot = Math.max(1, Math.ceil(max / rows));
  const dots = (n: number) => (n === 0 ? 0 : Math.max(1, Math.round(n / perDot)));
  const tickEvery = Math.ceil(buckets.length / 6);
  return (
    <figure className="w-full" aria-label="Emails per period by ML label">
      <div className="flex items-end gap-[6px]" style={{ height: rows * 9 }}>
        {buckets.map((b) => {
          const legit = dots(b.legitimate);
          const spam = dots(b.spam);
          const pending = dots(b.pending);
          const empty = Math.max(0, rows - legit - spam - pending);
          return (
            <div
              key={b.start}
              className="flex flex-1 flex-col items-center gap-[3px]"
              title={`${formatTick(b.start)} · ${b.legitimate} legitimate · ${b.spam} spam${b.pending ? ` · ${b.pending} pending` : ""}`}
            >
              {Array.from({ length: empty }, (_, i) => (
                <span key={`e${i}`} className="size-[6px] rounded-full bg-[#17171f]" />
              ))}
              {Array.from({ length: pending }, (_, i) => (
                <span key={`p${i}`} className="size-[6px] rounded-full border border-text-3" />
              ))}
              {Array.from({ length: spam }, (_, i) => (
                <span key={`s${i}`} className="size-[6px] rounded-full bg-[var(--spam)]" />
              ))}
              {Array.from({ length: legit }, (_, i) => (
                <span key={`l${i}`} className="size-[6px] rounded-full bg-[#5c5c6c]" />
              ))}
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex gap-[6px] text-[11px] text-text-3">
        {buckets.map((b, i) => (
          <span key={b.start} className="flex-1 text-center whitespace-nowrap">
            {i % tickEvery === 0 ? formatTick(b.start) : ""}
          </span>
        ))}
      </div>
      <figcaption className="sr-only">One dot ≈ {perDot} email(s)</figcaption>
    </figure>
  );
}
