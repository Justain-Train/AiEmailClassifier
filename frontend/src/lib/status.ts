import type { EmailStatus, Label, RiskLevel } from "@/api/types";
import type { BadgeTone } from "@/components/ui/badge";

export function isRunning(status: EmailStatus): boolean {
  return status === "received" || status === "investigating" || status === "explaining";
}

export const STATUS_TEXT: Record<EmailStatus, string> = {
  received: "Received",
  classified: "Classified",
  investigating: "Investigating",
  explaining: "Explaining",
  completed: "Completed",
  agent_failed: "Agent failed",
};

export function statusTone(status: EmailStatus): BadgeTone {
  if (status === "agent_failed") return "danger";
  if (isRunning(status)) return "info";
  if (status === "completed") return "success";
  return "neutral";
}

export const LABEL_TEXT: Record<Label, string> = { legitimate: "Legitimate", spam: "Spam" };
export function labelTone(label: Label): BadgeTone {
  return label === "spam" ? "purple" : "neutral";
}

export const RISK_TEXT: Record<RiskLevel, string> = { low: "Low", medium: "Medium", high: "High" };
export function riskTone(risk: RiskLevel): BadgeTone {
  return risk === "high" ? "danger" : risk === "medium" ? "warning" : "neutral";
}

export const TACTIC_TEXT: Record<string, string> = {
  urgency: "Urgency",
  authority_impersonation: "Authority impersonation",
  brand_impersonation: "Brand impersonation",
  credential_request: "Credential request",
  payment_request: "Payment request",
  suspicious_link: "Suspicious link",
  sender_spoofing: "Sender spoofing",
  reward_lure: "Reward lure",
  threat_or_fear: "Threat or fear",
  generic_greeting: "Generic greeting",
  attachment_lure: "Attachment lure",
  prompt_injection_attempt: "Prompt injection",
  other: "Other",
};
export function tacticText(t: string): string {
  return TACTIC_TEXT[t] ?? t;
}
