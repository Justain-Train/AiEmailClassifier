import type { Evidence } from "@/api/types";
import { highlightEvidence } from "@/lib/highlight";

/** Untrusted email text rendered as plain text, with evidence quotes marked (never HTML). */
export function HighlightedBody({
  body,
  evidence,
  activeId,
}: {
  body: string;
  evidence: Evidence[];
  activeId: string | null;
}) {
  const segments = highlightEvidence(body, evidence);
  return (
    <div
      className="email-body font-mono text-[13px] leading-6 text-text-2"
      data-testid="email-body"
    >
      {segments.map((seg, i) =>
        seg.evidenceIds.length === 0 ? (
          <span key={i}>{seg.text}</span>
        ) : (
          <mark
            key={i}
            data-evidence={seg.evidenceIds.join(" ")}
            className={`rounded-[3px] px-0.5 text-text transition-colors duration-150 ${
              activeId && seg.evidenceIds.includes(activeId) ? "bg-accent/45" : "bg-accent-soft"
            }`}
          >
            {seg.text}
          </mark>
        ),
      )}
    </div>
  );
}
