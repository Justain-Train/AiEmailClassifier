import { Badge } from "@/components/ui/badge";
import type { EmailStatus, Label, RiskLevel } from "@/api/types";
import {
  LABEL_TEXT,
  RISK_TEXT,
  STATUS_TEXT,
  isRunning,
  labelTone,
  riskTone,
  statusTone,
  tacticText,
} from "@/lib/status";

export function LabelBadge({ label }: { label: Label | null }) {
  if (!label) return <Badge tone="neutral">Pending</Badge>;
  return (
    <Badge tone={labelTone(label)} dot>
      {LABEL_TEXT[label]}
    </Badge>
  );
}

export function RiskBadge({ risk }: { risk: RiskLevel | null }) {
  if (!risk) return <span className="text-text-3">—</span>;
  return <Badge tone={riskTone(risk)}>{RISK_TEXT[risk]} risk</Badge>;
}

export function StatusPill({ status }: { status: EmailStatus }) {
  return (
    <Badge tone={statusTone(status)} live={isRunning(status)} dot={!isRunning(status)}>
      {STATUS_TEXT[status]}
    </Badge>
  );
}

/** "Likely phishing" is an agent finding, never an ML label (PRD). */
export function PhishingBadge() {
  return (
    <Badge tone="danger" title="Agent finding — not an ML label">
      Likely phishing
    </Badge>
  );
}

export function MockBadge() {
  return (
    <Badge tone="warning" size="sm" title="Served by the mock API — not project data">
      MOCK
    </Badge>
  );
}

export function TacticChips({ tactics }: { tactics: string[] }) {
  if (tactics.length === 0) return <span className="text-sm text-text-3">No tactics found</span>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {tactics.map((t) => (
        <Badge key={t} tone="neutral">
          {tacticText(t)}
        </Badge>
      ))}
    </div>
  );
}
