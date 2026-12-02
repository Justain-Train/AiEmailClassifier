import type { ReactNode } from "react";
import { Link } from "react-router";
import { Card } from "@/components/ui/card";
import { MiniBars } from "./MiniBars";
import { IconChevron } from "./icons";

export function StatCard({
  label,
  value,
  sub,
  tag,
  series,
  testId,
  to,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tag?: ReactNode;
  series?: number[];
  testId?: string;
  /** Makes the whole card a link, e.g. to the email list filtered to this number. */
  to?: string;
}) {
  const card = (
    <Card className="enter flat h-full" data-testid={to ? undefined : testId}>
      <div className="flex h-full flex-col justify-between gap-3">
        <div className="flex items-center justify-between gap-2">
          <span className="flex min-w-0 items-center gap-1 text-[13px] whitespace-nowrap text-text-2">
            <span className="truncate">{label}</span>
            {to && <IconChevron className="stat-link__arrow size-3.5 shrink-0" />}
          </span>
          {tag}
        </div>
        <div className="flex items-end justify-between gap-3">
          <div className="tabular text-[28px] leading-none font-semibold tracking-tight">
            {value}
          </div>
          {series && series.length > 0 && <MiniBars values={series} />}
        </div>
        {sub && <div className="truncate text-xs text-text-3">{sub}</div>}
      </div>
    </Card>
  );
  if (!to) return card;
  return (
    <Link
      to={to}
      data-testid={testId}
      aria-label={`${label}: view emails`}
      className="stat-link pressable block h-full rounded-[18px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      {card}
    </Link>
  );
}
