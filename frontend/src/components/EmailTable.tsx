import { Link } from "react-router";
import type { EmailSummary } from "@/api/types";
import { formatDateTime, parseSender, relativeTime } from "@/lib/format";
import { ConfidenceBar } from "./ConfidenceBar";
import { LabelBadge, PhishingBadge, RiskBadge, StatusPill } from "./Badges";

export type SortKey = "created_at" | "confidence";

function SortHeader({
  label,
  k,
  sort,
  onSort,
}: {
  label: string;
  k: SortKey;
  sort: string;
  onSort?: (s: string) => void;
}) {
  const active = sort.replace(/^-/, "") === k;
  const desc = sort.startsWith("-");
  if (!onSort) return <>{label}</>;
  return (
    <button
      type="button"
      className="pressable inline-flex items-center gap-1 hover:text-text"
      onClick={() => onSort(active && desc ? k : `-${k}`)}
      aria-label={`Sort by ${label}`}
    >
      {label}
      <span aria-hidden="true" className={active ? "text-accent-2" : "text-text-3/50"}>
        {active ? (desc ? "↓" : "↑") : "↕"}
      </span>
    </button>
  );
}

export function EmailTable({
  emails,
  now,
  sort = "-created_at",
  onSort,
  compact,
}: {
  emails: EmailSummary[];
  now: number;
  sort?: string;
  onSort?: (s: string) => void;
  compact?: boolean;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm" data-testid="email-table">
        <thead>
          <tr className="border-b border-line text-xs text-text-3">
            <th className="py-2.5 pr-3 pl-4 font-medium">
              <SortHeader label="Received" k="created_at" sort={sort} onSort={onSort} />
            </th>
            <th className="px-3 py-2.5 font-medium">Sender · Subject</th>
            <th className="px-3 py-2.5 font-medium">Label</th>
            <th className="px-3 py-2.5 font-medium">
              <SortHeader label="Confidence" k="confidence" sort={sort} onSort={onSort} />
            </th>
            {!compact && <th className="px-3 py-2.5 font-medium">Risk</th>}
            <th className="py-2.5 pr-4 pl-3 font-medium">Status</th>
          </tr>
        </thead>
        <tbody>
          {emails.map((e) => {
            const s = parseSender(e.sender);
            return (
              <tr key={e.id} className="row-hover border-b border-line/60 last:border-0">
                <td
                  className="py-3 pr-3 pl-4 align-top whitespace-nowrap text-text-2"
                  title={formatDateTime(e.created_at)}
                >
                  <span className="tabular">{relativeTime(e.created_at, now)}</span>
                </td>
                <td className="max-w-[420px] px-3 py-3 align-top">
                  <Link
                    to={`/emails/${e.id}`}
                    className="group block min-w-0 rounded-sm focus-visible:outline-2 focus-visible:outline-accent"
                  >
                    <div className="truncate text-[13px] text-text-2">
                      {s.name ?? s.address ?? "Unknown sender"}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="truncate text-text group-hover:text-accent-2">
                        {e.subject || "(no subject)"}
                      </span>
                      {e.likely_phishing && <PhishingBadge />}
                    </div>
                  </Link>
                </td>
                <td className="px-3 py-3 align-top">
                  <LabelBadge label={e.label} />
                </td>
                <td className="px-3 py-3 align-top">
                  <ConfidenceBar value={e.confidence} label={e.label} />
                </td>
                {!compact && (
                  <td className="px-3 py-3 align-top">
                    <RiskBadge risk={e.risk_level} />
                  </td>
                )}
                <td className="py-3 pr-4 pl-3 align-top">
                  <StatusPill status={e.status} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
