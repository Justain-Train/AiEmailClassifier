import { Link, useNavigate, useSearchParams } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { useEmails, useMetrics, useModel, useStats } from "@/api/hooks";
import { Panel } from "@/components/Panel";
import { StatCard } from "@/components/StatCard";
import { DotMatrix } from "@/components/DotMatrix";
import { Distribution } from "@/components/Distribution";
import { ErrorState } from "@/components/ErrorState";
import { MockBadge, RiskBadge } from "@/components/Badges";
import { RANGE_BUCKETS, bucketize, shareCells, tierCounts, type Tier } from "@/lib/activity";
import { DEFAULT_FILTERS, filtersToQuery, type Range } from "@/lib/filters";
import { formatInt, formatMs, formatPct, formatUsd, parseSender, relativeTime } from "@/lib/format";
import { headlineMetrics } from "@/lib/metrics";
import { isPlaceholder, overviewNumbers } from "@/lib/overview";
import { useNow } from "@/lib/hooks";

const RANGE_TEXT: Record<Range, string> = {
  "24h": "last 24 hours",
  "7d": "last 7 days",
  "30d": "last 30 days",
  all: "last 30 days",
};
const TIER_COLOR: Record<Tier, string> = {
  spam: "var(--accent)",
  spam_low: "rgb(139 124 246 / 0.4)",
  legit_low: "#9a9aab",
  legitimate: "#3a3a48",
  pending: "transparent",
};
const TIER_LABEL: Record<Tier, string> = {
  spam: "Spam · confident",
  spam_low: "Spam · low confidence",
  legit_low: "Legitimate · low confidence",
  legitimate: "Legitimate · confident",
  pending: "Not classified yet",
};
const PHISHING_RING = "0 0 0 1.5px var(--color-text, #ededf2)";

function tickFormatter(range: Range) {
  return (t: number) => {
    const d = new Date(t);
    return range === "24h"
      ? d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
  };
}

export function Overview() {
  const [params] = useSearchParams();
  const range = (
    ["24h", "7d", "30d"].includes(params.get("range") ?? "") ? params.get("range") : "24h"
  ) as Range;
  const now = useNow(30_000);
  const navigate = useNavigate();
  const stats = useStats();
  const recent = useEmails(
    filtersToQuery({ ...DEFAULT_FILTERS, range, pageSize: 100 }, Math.floor(now / 60_000) * 60_000),
  );
  const model = useModel();
  const metrics = useMetrics();

  if (stats.isError) return <ErrorState error={stats.error} onRetry={() => void stats.refetch()} />;

  const n = stats.data ? overviewNumbers(stats.data) : null;
  const mock = isPlaceholder(stats.data);
  const emails = recent.data?.items ?? [];
  const buckets = bucketize(emails, RANGE_BUCKETS[range], now);
  const threshold = model.data?.routing_legit_threshold ?? null;
  const cells = shareCells(emails, 64, threshold);
  const tiers = tierCounts(cells);
  const classifiedInGrid = cells.length - tiers.pending;
  const lowConfidence = tiers.spam_low + tiers.legit_low;
  const series = (k: "legitimate" | "spam" | "phishing") => buckets.slice(-12).map((b) => b[k]);
  const totalSeries = buckets.slice(-12).map((b) => b.legitimate + b.spam + b.pending);
  const testReport = metrics.data?.test_report ?? null;

  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-5">
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-5">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {n ? (
              <>
                <StatCard
                  testId="stat-total"
                  to="/emails"
                  label="Emails classified"
                  value={formatInt(n.classified)}
                  sub={
                    n.pending
                      ? `${formatInt(n.pending)} waiting for the model`
                      : `${formatInt(n.total)} received`
                  }
                  series={totalSeries}
                  tag={mock ? <MockBadge /> : undefined}
                />
                <StatCard
                  testId="stat-legit"
                  to="/emails?label=legitimate"
                  label="Legitimate"
                  value={formatInt(n.legitimate)}
                  sub={`${formatPct(n.legitimateShare)} of classified`}
                  series={series("legitimate")}
                />
                <StatCard
                  testId="stat-spam"
                  to="/emails?label=spam"
                  label="Spam"
                  value={formatInt(n.spam)}
                  sub={`${formatPct(n.spamShare)} of classified`}
                  series={series("spam")}
                />
                <StatCard
                  testId="stat-phishing"
                  to="/emails?phishing=yes"
                  label="Likely phishing"
                  value={formatInt(n.phishing)}
                  sub="Flagged by the investigation agent"
                  series={series("phishing")}
                  tag={
                    <Badge tone="purple" size="sm" title="An agent finding, not an ML label">
                      Agent finding
                    </Badge>
                  }
                />
              </>
            ) : (
              Array.from({ length: 4 }, (_, i) => <Skeleton key={i} height={118} radius={14} />)
            )}
          </div>

          <Panel
            testId="activity"
            title={
              <span className="flex items-center gap-2">
                Classified emails · {RANGE_TEXT[range]} {mock && <MockBadge />}
              </span>
            }
            description={
              recent.data
                ? `Based on the ${formatInt(emails.length)} most recent of ${formatInt(recent.data.total)} emails in range, by ML label.`
                : "Loading…"
            }
            action={
              <div className="flex items-center gap-3 text-xs text-text-2">
                <span className="flex items-center gap-1.5">
                  <span className="size-2 rounded-full bg-[#5c5c6c]" />
                  Legitimate
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="size-2 rounded-full bg-[var(--spam)]" />
                  Spam
                </span>
              </div>
            }
          >
            {recent.isPending ? (
              <Skeleton height={160} radius={10} />
            ) : emails.length === 0 ? (
              <EmptyState
                bare
                title="No emails in this range"
                text="Submit emails through the API or pick a longer range."
              />
            ) : (
              <DotMatrix buckets={buckets} formatTick={tickFormatter(range)} />
            )}
          </Panel>

          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {n && stats.data && (
              <>
                <StatCard
                  label="Routed to agents"
                  value={formatPct(stats.data.routed_to_agents_pct, { isPercent: true })}
                  sub="Spam or low ML confidence"
                />
                <StatCard
                  label="Agent failures"
                  value={formatPct(stats.data.agent_failure_pct, { isPercent: true })}
                  sub={`${formatInt(n.needsRetry)} email(s) to retry`}
                />
                <StatCard
                  label="Avg ML latency"
                  value={formatMs(stats.data.avg_ml_latency_ms)}
                  sub="Per email, server side"
                />
                <StatCard
                  label="Avg agent latency"
                  value={formatMs(stats.data.avg_agent_latency_ms)}
                  sub={`LLM cost ${formatUsd(stats.data.total_llm_cost_usd)}`}
                />
              </>
            )}
          </div>
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <Panel title="ML label distribution" description="All stored emails">
              {n ? (
                <Distribution
                  rows={[
                    {
                      key: "legitimate",
                      label: "Legitimate",
                      value: n.legitimate,
                      color: "#5c5c6c",
                    },
                    { key: "spam", label: "Spam", value: n.spam, color: "var(--spam)" },
                  ]}
                />
              ) : (
                <Skeleton height={80} />
              )}
            </Panel>
            <Panel title="Agent risk level" description="Investigated emails only">
              {stats.data ? (
                <Distribution
                  rows={[
                    {
                      key: "high",
                      label: "High",
                      value: stats.data.by_risk.high ?? 0,
                      color: "#ff8a7a",
                    },
                    {
                      key: "medium",
                      label: "Medium",
                      value: stats.data.by_risk.medium ?? 0,
                      color: "#f5b462",
                    },
                    {
                      key: "low",
                      label: "Low",
                      value: stats.data.by_risk.low ?? 0,
                      color: "#5c5c6c",
                    },
                  ]}
                />
              ) : (
                <Skeleton height={80} />
              )}
            </Panel>
          </div>
        </div>

        <aside className="flex min-w-0 flex-col gap-5">
          <Panel
            testId="spam-share"
            title="Spam share by ML confidence"
            description={
              threshold === null
                ? "Most recent emails, newest first"
                : `Most recent ${formatInt(cells.length)} emails, newest first. Low confidence = the model's probability for its label is below the routing threshold (${threshold.toFixed(2)}).`
            }
          >
            {recent.data ? (
              <div className="flex flex-col gap-4">
                <div className="flex items-baseline gap-2">
                  <span className="tabular text-[44px] leading-none font-semibold tracking-tight">
                    {formatInt(tiers.spam + tiers.spam_low)}
                  </span>
                  <span className="tabular text-xl text-text-3">
                    / {formatInt(classifiedInGrid)}
                  </span>
                  <span className="ml-auto text-right text-xs text-text-2">
                    ML spam
                    <br />
                    <span className="text-text-3" data-testid="low-confidence-count">
                      {formatInt(lowConfidence)} low confidence
                    </span>
                  </span>
                </div>
                <Distribution
                  rows={(["spam", "spam_low", "legit_low", "legitimate"] as const).map((t) => ({
                    key: t,
                    label: TIER_LABEL[t],
                    value: tiers[t],
                    color: TIER_COLOR[t],
                  }))}
                />
                <div
                  className="grid grid-cols-16 gap-[5px]"
                  aria-label="Most recent emails by ML label and confidence"
                >
                  {cells.map((c) => (
                    <span
                      key={c.id}
                      className={`aspect-square rounded-[3px] ${c.tier === "pending" ? "border border-line-strong" : ""}`}
                      style={{
                        background: TIER_COLOR[c.tier],
                        boxShadow: c.phishing ? PHISHING_RING : undefined,
                      }}
                      title={`${TIER_LABEL[c.tier]}${c.confidence === null ? "" : ` (${formatPct(c.confidence)})`}${c.phishing ? " · likely phishing (agent finding)" : ""}`}
                    />
                  ))}
                </div>
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-text-3">
                  <span className="flex items-center gap-1.5">
                    <span
                      className="size-2 rounded-[2px]"
                      style={{ background: TIER_COLOR.spam, boxShadow: PHISHING_RING }}
                    />
                    Ring = likely phishing (agent finding)
                  </span>
                </div>
              </div>
            ) : (
              <Skeleton height={180} />
            )}
          </Panel>

          <Panel
            testId="recent-suspicious"
            title="Recent suspicious"
            action={
              <Link to="/emails?risk=high" className="text-xs text-accent-2 hover:underline">
                View all
              </Link>
            }
            bodyClassName="!px-0 !pb-1"
          >
            {stats.data && stats.data.recent_suspicious.length === 0 && (
              <p className="px-4 pb-3 text-sm text-text-3">Nothing suspicious yet.</p>
            )}
            <ul>
              {stats.data?.recent_suspicious.map((e) => {
                const s = parseSender(e.sender);
                return (
                  <li key={e.id}>
                    <Link
                      to={`/emails/${e.id}`}
                      className="row-hover flex items-center gap-3 border-t border-line/60 px-4 py-2.5"
                    >
                      <span
                        className={`size-1.5 shrink-0 rounded-full ${e.likely_phishing ? "bg-accent" : "bg-[#f5b462]"}`}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px]">
                          {e.subject || "(no subject)"}
                        </span>
                        <span className="block truncate text-xs text-text-3">
                          {s.name ?? s.address} · {relativeTime(e.created_at, now)}
                        </span>
                      </span>
                      <RiskBadge risk={e.risk_level} />
                    </Link>
                  </li>
                );
              })}
            </ul>
          </Panel>

          {n && n.needsRetry > 0 && (
            <div
              className="enter rounded-[14px] border border-accent/30 bg-accent-soft p-4"
              data-testid="failure-callout"
            >
              <div className="text-sm font-medium">
                {formatInt(n.needsRetry)} investigation{n.needsRetry === 1 ? "" : "s"} failed
              </div>
              <p className="mt-1 text-xs text-text-2">
                The ML label is still stored. Open the email to retry the agents.
              </p>
              <div className="mt-3 flex gap-2">
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => navigate("/emails?status=agent_failed")}
                >
                  Review failures
                </Button>
                {n.running > 0 && (
                  <span className="self-center text-xs text-text-3">{n.running} running now</span>
                )}
              </div>
            </div>
          )}
          <Panel
            testId="model-card"
            title="Served model"
            description={
              model.data ? `${model.data.family} · ${model.data.feature_set}` : undefined
            }
            action={
              model.data ? (
                <Badge tone="neutral">{model.data.git_sha.slice(0, 7)}</Badge>
              ) : undefined
            }
          >
            {model.isError ? (
              <p className="text-sm text-text-3">No model loaded.</p>
            ) : (
              <div className="flex flex-col gap-3">
                <div
                  className="truncate font-mono text-xs text-text-2"
                  title={model.data?.model_version}
                >
                  {model.data?.model_version ?? "—"}
                </div>
                {testReport ? (
                  <dl className="grid grid-cols-4 gap-2">
                    {headlineMetrics(testReport).map((m) => (
                      <div key={m.key}>
                        <dt className="text-[11px] text-text-3">{m.label}</dt>
                        <dd className="tabular text-sm">
                          {m.value === null ? "—" : m.value.toFixed(3)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                ) : (
                  <p className="text-sm text-text-3" data-testid="no-test-report">
                    Final evaluation not yet run.
                  </p>
                )}
                <Link to="/evaluation" className="text-xs text-accent-2 hover:underline">
                  Evaluation details
                </Link>
              </div>
            )}
          </Panel>
        </aside>
      </div>
    </div>
  );
}
