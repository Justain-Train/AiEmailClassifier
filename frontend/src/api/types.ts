import type { components, paths } from "./schema";

type S = components["schemas"];
export type EmailSummary = S["EmailSummary"];
export type EmailDetail = S["EmailDetail"];
export type EmailPage = S["Page_EmailSummary_"];
export type DashboardStats = S["DashboardStats"];
export type MetricsReport = S["MetricsReport"];
export type ModelInfo = S["ModelInfo"];
export type HealthResponse = S["HealthResponse"];
export type Evidence = S["Evidence"];
export type InvestigationResult = S["InvestigationResult"];
export type ExplanationResult = S["ExplanationResult"];
export type AgentRunMeta = S["AgentRunMeta"];
export type MLPrediction = S["MLPrediction"];
export type EmailFeatures = S["EmailFeatures"];
export type ErrorResponse = S["ErrorResponse"];

export type Label = NonNullable<EmailSummary["label"]>;
export type RiskLevel = NonNullable<EmailSummary["risk_level"]>;
export type EmailStatus = EmailSummary["status"];
export type Location = Evidence["location"];
export type EmailListQuery = NonNullable<paths["/api/v1/emails"]["get"]["parameters"]["query"]>;
