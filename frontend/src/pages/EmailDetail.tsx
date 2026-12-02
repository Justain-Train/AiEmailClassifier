import { useState } from "react";
import { Link, useParams } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { useEmail, useInvestigate } from "@/api/hooks";
import type { AgentRunMeta, EmailDetail as Detail } from "@/api/types";
import { Panel } from "@/components/Panel";
import { ErrorState } from "@/components/ErrorState";
import { ConfidenceBar } from "@/components/ConfidenceBar";
import { HighlightedBody } from "@/components/HighlightedBody";
import { EvidenceList } from "@/components/EvidenceList";
import { LabelBadge, PhishingBadge, RiskBadge, StatusPill, TacticChips } from "@/components/Badges";
import { IconArrowLeft } from "@/components/icons";
import { defang } from "@/lib/defang";
import { formatDateTime, formatMs, formatPct, formatUsd, parseSender } from "@/lib/format";
import { ROUTING_TEXT, agentView } from "@/lib/routing";

function MetaTable({ meta }: { meta: AgentRunMeta }) {
  const rows: [string, string][] = [
    ["Status", meta.status],
    ["Prompt", meta.prompt_version],
    ["Model", meta.llm_model],
    ["Attempts", String(meta.attempts)],
    ["Grounding rejected", String(meta.grounding_rejected)],
    ["Latency", formatMs(meta.latency_ms)],
    ["Tokens in / out", `${meta.input_tokens} / ${meta.output_tokens}`],
    ["Cost", formatUsd(meta.cost_usd)],
  ];
  if (meta.error) rows.push(["Error", meta.error]);
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-text-3">{k}</dt>
          <dd className="truncate font-mono text-text-2">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function AgentPanel({
  d,
  active,
  setActive,
}: {
  d: Detail;
  active: string | null;
  setActive: (id: string) => void;
}) {
  const view = agentView(d);
  const investigate = useInvestigate(d.id);
  const rerun = (
    <Button
      size="sm"
      variant="secondary"
      loading={investigate.isPending}
      onClick={() => investigate.mutate()}
    >
      {view === "done" ? "Re-run investigation" : view === "failed" ? "Retry agents" : "Run anyway"}
    </Button>
  );
  const inv = d.investigation.result;
  const expl = d.explanation.result;

  if (view === "running")
    return (
      <Panel
        testId="agent-panel"
        title={
          <span className="flex items-center gap-2">
            <Spinner size={14} /> Agents running…
          </span>
        }
        description={
          d.status === "explaining"
            ? "Investigation done; writing the explanation."
            : "Investigating the email."
        }
      >
        <div className="flex flex-col gap-2">
          <Skeleton height={14} width="70%" />
          <Skeleton height={12} />
          <Skeleton height={12} width="85%" />
        </div>
      </Panel>
    );
  if (view === "failed")
    return (
      <Panel
        testId="agent-panel"
        title="The agents could not finish"
        description="The ML label above is still valid. You can retry the investigation."
        action={rerun}
      >
        {d.investigation.meta?.error && (
          <p className="font-mono text-xs text-[#ff8a7a]">{d.investigation.meta.error}</p>
        )}
        {investigate.isError && (
          <p className="mt-2 text-xs text-[#ff8a7a]">
            Retry failed: {(investigate.error as Error).message}
          </p>
        )}
      </Panel>
    );
  if (view === "routed_out" || view === "not_run")
    return (
      <Panel
        testId="agent-panel"
        title={view === "routed_out" ? "No investigation needed" : "Not investigated"}
        description={
          view === "routed_out"
            ? "The model is highly confident this email is legitimate, so the agents were skipped."
            : "The agents have not run on this email."
        }
        action={rerun}
      >
        <span />
      </Panel>
    );
  if (view === "not_classified")
    return (
      <Panel
        testId="agent-panel"
        title="Waiting for the model"
        description="This email has not been classified yet."
      >
        <span />
      </Panel>
    );

  return (
    <Panel
      testId="agent-panel"
      title={expl?.headline ?? inv?.summary ?? "Investigation"}
      description={
        <span className="flex flex-wrap items-center gap-2">
          <RiskBadge risk={inv?.risk_level ?? null} />
          {inv?.likely_phishing && <PhishingBadge />}
          <span className="text-text-3">Agent assessment: {inv?.agent_assessment}</span>
        </span>
      }
      action={rerun}
    >
      <div className="flex flex-col gap-4">
        {expl && <p className="text-sm leading-6 text-text-2">{expl.summary}</p>}
        {expl && expl.key_points.length > 0 && (
          <ul className="flex flex-col gap-2">
            {expl.key_points.map((kp, i) => (
              <li key={i} className="flex gap-2 text-sm">
                <span className="mt-2 size-1.5 shrink-0 rounded-full bg-accent" />
                <span>
                  {kp.text}{" "}
                  {kp.evidence_ids.map((id) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setActive(id)}
                      className={`pressable mr-1 rounded px-1 font-mono text-[11px] ${active === id ? "bg-accent text-bg" : "bg-panel-2 text-accent-2"}`}
                    >
                      {id}
                    </button>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        )}
        {expl && <p className="text-xs text-text-3">{expl.confidence_statement}</p>}
        {inv && <TacticChips tactics={inv.tactics} />}
      </div>
    </Panel>
  );
}

export function EmailDetail() {
  const { id = "" } = useParams();
  const q = useEmail(id);
  const [active, setActiveState] = useState<string | null>(null);

  const setActive = (evId: string) => {
    setActiveState((cur) => (cur === evId ? null : evId));
    document
      .querySelector(`[data-evidence~="${CSS.escape(evId)}"]`)
      ?.scrollIntoView({ block: "center", behavior: "smooth" });
  };

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.isPending)
    return (
      <div className="mx-auto flex max-w-[1400px] flex-col gap-4">
        <Skeleton height={64} radius={14} />
        <Skeleton height={320} radius={14} />
      </div>
    );

  const d = q.data;
  const sender = parseSender(d.email.sender);
  const cls = d.classification;
  const inv = d.investigation.result;
  const evidence = inv?.evidence ?? [];

  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-5">
      <div className="enter flex flex-wrap items-start gap-4">
        <Link
          to="/emails"
          className="pressable mt-1 rounded-lg border border-line p-1.5 text-text-2 hover:text-text"
          aria-label="Back to emails"
        >
          <IconArrowLeft />
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-xl font-semibold tracking-tight" data-testid="email-subject">
            {d.email.subject || "(no subject)"}
          </h1>
          <div className="mt-1 truncate text-sm text-text-2">
            {sender.name && <span className="text-text">{sender.name} </span>}
            {sender.address && <span className="font-mono text-xs">&lt;{sender.address}&gt;</span>}
            <span className="text-text-3"> · {formatDateTime(d.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <LabelBadge label={cls?.label ?? null} />
          <ConfidenceBar value={cls?.confidence ?? null} label={cls?.label ?? null} wide />
          {inv?.likely_phishing && <PhishingBadge />}
          <StatusPill status={d.status} />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="flex min-w-0 flex-col gap-5">
          <AgentPanel d={d} active={active} setActive={setActive} />
          <Panel
            title="Email"
            description="Plain text. Highlights are the agent's quoted evidence."
          >
            <HighlightedBody body={d.email.body} evidence={evidence} activeId={active} />
          </Panel>
        </div>

        <aside className="flex min-w-0 flex-col gap-5">
          <Panel
            title="ML classification"
            description={
              cls ? (
                <span className="font-mono text-xs">{cls.model_version}</span>
              ) : (
                "Not classified yet"
              )
            }
          >
            {cls ? (
              <div className="flex flex-col gap-4">
                <div className="grid grid-cols-2 gap-3 text-sm">
                  {(["legitimate", "spam"] as const).map((l) => (
                    <div key={l} className="rounded-lg border border-line p-2.5">
                      <div className="text-xs text-text-3">P({l})</div>
                      <div className="tabular text-lg">
                        {formatPct(cls.probabilities[l] ?? null)}
                      </div>
                    </div>
                  ))}
                </div>
                {cls.relevant_features.length > 0 && (
                  <ul className="flex flex-col gap-1.5">
                    {cls.relevant_features.map((f) => {
                      const c = f.contribution ?? 0;
                      return (
                        <li
                          key={f.name}
                          className="grid grid-cols-[1fr_90px] items-center gap-3 text-xs"
                        >
                          <span
                            className="truncate font-mono text-text-2"
                            title={`${f.source}: ${String(f.value)}`}
                          >
                            {f.name}
                          </span>
                          <span
                            className="flex h-1.5 overflow-hidden rounded-full bg-line"
                            title={f.contribution === null ? "no contribution" : c.toFixed(2)}
                          >
                            <span
                              style={{
                                width: `${Math.min(100, Math.abs(c) * 100)}%`,
                                background: c >= 0 ? "var(--spam)" : "var(--legit)",
                              }}
                            />
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {d.routing && (
                  <div className="text-xs text-text-3">
                    Routing: {ROUTING_TEXT[d.routing.reason] ?? d.routing.reason} · threshold{" "}
                    {d.routing.threshold}
                  </div>
                )}
              </div>
            ) : (
              <Skeleton height={60} />
            )}
          </Panel>

          {inv && (
            <Panel
              title="Evidence"
              description={`${evidence.length} grounded quote${evidence.length === 1 ? "" : "s"}`}
            >
              <EvidenceList evidence={evidence} activeId={active} onSelect={setActive} />
            </Panel>
          )}

          {(inv?.suspicious_elements.length || d.features) && (
            <Panel title="Sender & links">
              <div className="flex flex-col gap-3 text-sm">
                {d.features && (
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
                    <dt className="text-text-3">Sender domain</dt>
                    <dd className="font-mono text-text-2">
                      {d.features.sender_domain ? defang(d.features.sender_domain) : "—"}
                    </dd>
                    <dt className="text-text-3">Name/domain mismatch</dt>
                    <dd className="text-text-2">
                      {d.features.display_name_domain_mismatch === null
                        ? "—"
                        : d.features.display_name_domain_mismatch
                          ? "Yes"
                          : "No"}
                    </dd>
                    <dt className="text-text-3">Links</dt>
                    <dd className="text-text-2">{d.features.num_urls}</dd>
                  </dl>
                )}
                {d.features && d.features.urls.length > 0 && (
                  <ul className="flex flex-col gap-1" data-testid="url-list">
                    {d.features.urls.map((u) => (
                      <li
                        key={u.url}
                        className="email-body rounded-md bg-panel-2 px-2 py-1 font-mono text-xs text-text-2"
                      >
                        {defang(u.url)}
                      </li>
                    ))}
                  </ul>
                )}
                {inv?.suspicious_elements.map((el, i) => (
                  <div key={i} className="rounded-lg border border-line p-2.5">
                    <div className="flex items-center gap-2 text-xs">
                      <Badge tone="warning" size="sm">
                        {el.type}
                      </Badge>
                      <span className="email-body font-mono text-text">
                        {el.type === "url" ? defang(el.value) : el.value}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-text-2">{el.reason}</div>
                  </div>
                ))}
              </div>
            </Panel>
          )}

          {(d.investigation.meta || d.explanation.meta) && (
            <Panel title="Agent runs">
              <div className="flex flex-col gap-3">
                {[d.investigation.meta, d.explanation.meta].map((m) =>
                  m ? (
                    <details key={m.agent} className="group rounded-lg border border-line p-2.5">
                      <summary className="cursor-pointer list-none text-sm capitalize select-none">
                        <span className="text-text-3 group-open:hidden">▸ </span>
                        <span className="hidden text-text-3 group-open:inline">▾ </span>
                        {m.agent}{" "}
                        <span className="text-xs text-text-3">
                          · {m.status} · {formatMs(m.latency_ms)}
                        </span>
                      </summary>
                      <div className="mt-2">
                        <MetaTable meta={m} />
                      </div>
                    </details>
                  ) : null,
                )}
              </div>
            </Panel>
          )}
        </aside>
      </div>
    </div>
  );
}
