import type { ReactNode } from "react";
import { Link, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";
import { Badge } from "@/components/ui/badge";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Button } from "@/components/ui/button";
import { useHealth, useStats } from "@/api/hooks";
import { USE_MOCKS } from "@/lib/env";
import { formatInt, formatPct, relativeTime } from "@/lib/format";
import { overviewNumbers } from "@/lib/overview";
import type { Range } from "@/lib/filters";
import { useNow } from "@/lib/hooks";
import { isNavActive } from "@/lib/nav";
import { MockBanner } from "./MockBanner";
import {
  IconAlert,
  IconChart,
  IconGrid,
  IconInbox,
  IconLogo,
  IconSearch,
  IconShield,
} from "./icons";

function NavItem({
  to,
  icon,
  label,
  count,
}: {
  to: string;
  icon: ReactNode;
  label: string;
  count?: number;
}) {
  const location = useLocation();
  const active = isNavActive(to, location.pathname, location.search);
  return (
    <Link
      to={to}
      aria-current={active ? "page" : undefined}
      className={`pressable flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13.5px] ${
        active
          ? "bg-panel-2 text-text shadow-[inset_0_0_0_1px_var(--line)]"
          : "text-text-2 hover:bg-panel-2/60 hover:text-text"
      }`}
    >
      <span className={active ? "text-accent-2" : "text-text-3"}>{icon}</span>
      <span className="flex-1">{label}</span>
      {count !== undefined && (
        <span className="tabular text-xs text-text-3">{formatInt(count)}</span>
      )}
    </Link>
  );
}

function Sidebar() {
  const stats = useStats();
  const n = stats.data ? overviewNumbers(stats.data) : null;
  const health = useHealth();
  const navigate = useNavigate();
  const routed = stats.data?.routed_to_agents_pct ?? null;
  return (
    <aside className="sticky top-0 flex h-screen w-[244px] shrink-0 flex-col gap-5 border-r border-line bg-bg px-3 py-4">
      <div className="flex items-center gap-2.5 px-1.5">
        <IconLogo />
        <div className="leading-tight">
          <div className="text-[14px] font-semibold">Mailguard</div>
          <div className="text-[11px] text-text-3">Email classification</div>
        </div>
      </div>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          const q = new FormData(e.currentTarget).get("q");
          navigate(`/emails${typeof q === "string" && q ? `?q=${encodeURIComponent(q)}` : ""}`);
        }}
      >
        <label className="flex items-center gap-2 rounded-lg border border-line bg-panel px-2.5 py-1.5 text-text-3 focus-within:border-accent/60">
          <IconSearch />
          <input
            name="q"
            placeholder="Search emails"
            aria-label="Search emails"
            className="w-full bg-transparent text-[13px] text-text outline-none placeholder:text-text-3"
          />
        </label>
      </form>
      <nav className="flex flex-col gap-0.5" aria-label="Main">
        <NavItem to="/" icon={<IconGrid />} label="Overview" />
        <NavItem to="/emails" icon={<IconInbox />} label="All emails" count={n?.total} />
        <NavItem
          to="/emails?phishing=yes"
          icon={<IconShield />}
          label="Likely phishing"
          count={n?.phishing}
        />
        <NavItem
          to="/emails?status=agent_failed"
          icon={<IconAlert />}
          label="Agent failures"
          count={n?.needsRetry}
        />
        <NavItem to="/evaluation" icon={<IconChart />} label="Evaluation" />
      </nav>
      <div className="flex flex-col gap-1">
        <div className="px-2.5 text-[11px] font-medium tracking-wide text-text-3 uppercase">
          ML labels
        </div>
        <Link
          to="/emails?label=legitimate"
          className="row-hover flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13px] text-text-2"
        >
          <span className="size-2 rounded-full bg-[var(--legit)]" />{" "}
          <span className="flex-1">Legitimate</span>
          <span className="tabular text-xs text-text-3">{n ? formatInt(n.legitimate) : "—"}</span>
        </Link>
        <Link
          to="/emails?label=spam"
          className="row-hover flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13px] text-text-2"
        >
          <span className="size-2 rounded-full bg-[var(--spam)]" />{" "}
          <span className="flex-1">Spam</span>
          <span className="tabular text-xs text-text-3">{n ? formatInt(n.spam) : "—"}</span>
        </Link>
      </div>
      <div className="mt-auto rounded-xl border border-line bg-panel p-3">
        <div className="flex items-center justify-between text-xs">
          <span className="text-text-2">Routed to agents</span>
          <span className="tabular text-text">
            {formatPct(routed, { isPercent: true, digits: 0 })}
          </span>
        </div>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line">
          <div
            className="h-full rounded-full bg-accent"
            style={{ width: `${Math.min(100, routed ?? 0)}%` }}
          />
        </div>
        <div
          className="mt-2.5 truncate text-[11px] text-text-3"
          title={health.data?.model_version ?? undefined}
        >
          Model: {health.data?.model_version ?? (health.isError ? "API unreachable" : "—")}
        </div>
      </div>
    </aside>
  );
}

const TITLES: [RegExp, string][] = [
  [/^\/$/, "Overview"],
  [/^\/emails\/[^/]+$/, "Investigation"],
  [/^\/emails/, "Emails"],
  [/^\/evaluation/, "Evaluation"],
];

function TopBar() {
  const { pathname } = useLocation();
  const [params, setParams] = useSearchParams();
  const stats = useStats();
  const health = useHealth();
  const now = useNow();
  const title = TITLES.find(([re]) => re.test(pathname))?.[1] ?? "";
  const showRange = pathname === "/" || pathname === "/emails";
  const range = (params.get("range") as Range | null) ?? (pathname === "/" ? "24h" : "all");
  const live = health.data?.status === "ok";
  const navigate = useNavigate();
  return (
    <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-line bg-bg/85 px-6 backdrop-blur">
      <div className="flex min-w-0 items-center gap-2 text-sm">
        <span className="text-text-3">Mailguard</span>
        <span className="text-text-3">/</span>
        <span className="font-medium">{title}</span>
      </div>
      <div className="ml-auto flex items-center gap-3">
        {health.isError ? (
          <Badge tone="danger" dot>
            Offline
          </Badge>
        ) : (
          <Badge tone={live ? "success" : "warning"} live={live} dot={!live}>
            {live ? "Live" : "Degraded"}
          </Badge>
        )}
        <span className="tabular hidden text-xs text-text-3 md:inline" data-testid="updated-at">
          {stats.dataUpdatedAt
            ? `Updated ${relativeTime(new Date(stats.dataUpdatedAt).toISOString(), now)}`
            : "Loading…"}
        </span>
        {showRange && (
          <SegmentedControl<Range>
            size="sm"
            aria-label="Time range"
            value={range}
            onChange={(v) => {
              const next = new URLSearchParams(params);
              next.set("range", v);
              next.delete("page");
              setParams(next);
            }}
            options={[
              { value: "24h", label: "24h" },
              { value: "7d", label: "7d" },
              { value: "30d", label: "30d" },
              ...(pathname === "/emails" ? [{ value: "all" as const, label: "All" }] : []),
            ]}
          />
        )}
        <Button size="sm" variant="primary" onClick={() => navigate("/emails?phishing=yes")}>
          Review flagged
        </Button>
      </div>
    </header>
  );
}

export function AppShell() {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        {USE_MOCKS && <MockBanner />}
        <TopBar />
        <main className="flex-1 px-6 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
