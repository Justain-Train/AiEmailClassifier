const int = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export function formatInt(n: number): string {
  return n >= 10_000 ? compact.format(n) : int.format(n);
}

/** `value` is a fraction (0–1) unless `isPercent` (already 0–100, as /stats returns). */
export function formatPct(
  value: number | null | undefined,
  opts: { isPercent?: boolean; digits?: number } = {},
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const pct = opts.isPercent ? value : value * 100;
  return `${pct.toFixed(opts.digits ?? 1)}%`;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function formatUsd(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return v === 0 ? "$0" : v < 0.01 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`;
}

export function relativeTime(iso: string, now: number = Date.now()): string {
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** "Bank X <alerts@x.example>" → { name: "Bank X", address: "alerts@x.example" } */
export function parseSender(sender: string | null | undefined): {
  name: string | null;
  address: string | null;
} {
  if (!sender) return { name: null, address: null };
  const m = /^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$/.exec(sender);
  if (m) return { name: m[1]?.trim() || null, address: m[2]?.trim() ?? null };
  return { name: null, address: sender.trim() };
}
