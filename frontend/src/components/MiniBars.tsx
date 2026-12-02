/** A small bar sparkline (decorative; the number next to it is the data). */
export function MiniBars({
  values,
  highlightLast = true,
}: {
  values: number[];
  highlightLast?: boolean;
}) {
  const max = Math.max(1, ...values);
  return (
    <div className="flex h-8 items-end gap-[3px]" aria-hidden="true">
      {values.map((v, i) => (
        <span
          key={i}
          className="w-[5px] rounded-[2px]"
          style={{
            height: `${Math.max(8, (v / max) * 100)}%`,
            background:
              highlightLast && i === values.length - 1
                ? "var(--accent)"
                : v > 0
                  ? "#3a3a4a"
                  : "#22222c",
          }}
        />
      ))}
    </div>
  );
}
