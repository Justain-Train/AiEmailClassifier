import type { Evidence } from "@/api/types";
import { defang } from "@/lib/defang";
import { tacticText } from "@/lib/status";

export function EvidenceList({
  evidence,
  activeId,
  onSelect,
}: {
  evidence: Evidence[];
  activeId: string | null;
  onSelect: (id: string) => void;
}) {
  if (evidence.length === 0) return <p className="text-sm text-text-3">No grounded evidence.</p>;
  return (
    <ul className="flex flex-col gap-2" data-testid="evidence-list">
      {evidence.map((ev) => {
        const quote = ev.location === "url" ? defang(ev.quote) : ev.quote;
        return (
          <li key={ev.id} id={`evidence-${ev.id}`}>
            <button
              type="button"
              onClick={() => onSelect(ev.id)}
              className={`pressable w-full rounded-lg border px-3 py-2.5 text-left ${
                activeId === ev.id
                  ? "border-accent/60 bg-accent-soft"
                  : "border-line hover:border-line-strong"
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-accent-2">{tacticText(ev.tactic)}</span>
                <span className="text-text-3">{ev.location}</span>
              </div>
              <div className="email-body mt-1 font-mono text-[12.5px] text-text">“{quote}”</div>
              <div className="mt-1 text-xs text-text-2">{ev.rationale}</div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
