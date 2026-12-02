import type { EmailDetail } from "@/api/types";

export type AgentView = "not_classified" | "routed_out" | "running" | "failed" | "done" | "not_run";

/** Which agent panel state the investigation page shows (DASHBOARD.md §3.3). */
export function agentView(d: EmailDetail): AgentView {
  if (d.status === "received") return "not_classified";
  if (d.status === "investigating" || d.status === "explaining") return "running";
  if (d.status === "agent_failed") return "failed";
  if (d.investigation.result) return "done";
  if (d.routing && !d.routing.run_agents) return "routed_out";
  return "not_run";
}

export const ROUTING_TEXT: Record<string, string> = {
  high_confidence_legitimate: "High-confidence legitimate",
  suspicious_label: "Classified spam",
  low_confidence: "Low ML confidence",
  agents_disabled: "Agents disabled",
  manual: "Run manually",
};
