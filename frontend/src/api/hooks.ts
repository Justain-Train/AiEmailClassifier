import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type {
  DashboardStats,
  EmailDetail,
  EmailListQuery,
  EmailPage,
  HealthResponse,
  MetricsReport,
  ModelInfo,
} from "./types";
import { isRunning } from "@/lib/status";

/** Dashboard data refreshes on its own; the "Live" pill shows the last update. */
export const LIVE_REFRESH_MS = 15_000;

export function useStats() {
  return useQuery({
    queryKey: ["stats"],
    queryFn: () => request<DashboardStats>("/stats"),
    refetchInterval: LIVE_REFRESH_MS,
  });
}

export function useEmails(query: EmailListQuery) {
  return useQuery({
    queryKey: ["emails", query],
    queryFn: () => request<EmailPage>("/emails", { query: { ...query } }),
    placeholderData: keepPreviousData,
    refetchInterval: LIVE_REFRESH_MS,
  });
}

export function useEmail(id: string) {
  return useQuery({
    queryKey: ["email", id],
    queryFn: () => request<EmailDetail>(`/emails/${id}`),
    // Poll while the agents are working (DASHBOARD.md §3.3).
    refetchInterval: (q) => (q.state.data && isRunning(q.state.data.status) ? 2_000 : false),
  });
}

export function useMetrics() {
  return useQuery({ queryKey: ["metrics"], queryFn: () => request<MetricsReport>("/metrics") });
}

export function useModel() {
  return useQuery({ queryKey: ["model"], queryFn: () => request<ModelInfo>("/models/current") });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => request<HealthResponse>("/health"),
    refetchInterval: LIVE_REFRESH_MS,
  });
}

export function useInvestigate(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<EmailDetail>(`/emails/${id}/investigate`, { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(["email", id], data);
      void qc.invalidateQueries({ queryKey: ["emails"] });
      void qc.invalidateQueries({ queryKey: ["stats"] });
    },
  });
}
