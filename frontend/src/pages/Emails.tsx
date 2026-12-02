import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { Pagination } from "@/components/ui/pagination";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Select } from "@/components/ui/select";
import { TextField } from "@/components/ui/text-field";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { Button } from "@/components/ui/button";
import { useEmails } from "@/api/hooks";
import { Panel } from "@/components/Panel";
import { EmailTable } from "@/components/EmailTable";
import { ErrorState } from "@/components/ErrorState";
import {
  DEFAULT_FILTERS,
  filtersFromSearch,
  filtersToQuery,
  filtersToSearch,
  type Filters,
} from "@/lib/filters";
import { formatInt } from "@/lib/format";
import { useDebounced, useNow } from "@/lib/hooks";
import { STATUS_TEXT } from "@/lib/status";
import type { EmailListQuery } from "@/api/types";

const ANY = "any";

export function Emails() {
  const [params, setParams] = useSearchParams();
  const filters = filtersFromSearch(params);
  const now = useNow(30_000);
  const [search, setSearch] = useState(filters.q);
  // Back/forward or a sidebar search changes the URL: keep the box in sync (state adjusted during render).
  const [urlQ, setUrlQ] = useState(filters.q);
  if (urlQ !== filters.q) {
    setUrlQ(filters.q);
    setSearch(filters.q);
  }
  const debounced = useDebounced(search, 300);

  // Functional update: two changes in one event (page size + page) must not overwrite each other.
  const update = (patch: Partial<Filters>) => {
    setParams((prev) => filtersToSearch({ ...filtersFromSearch(prev), page: 1, ...patch }));
  };

  // Debounced search → URL (DASHBOARD.md §3.2).
  useEffect(() => {
    if (debounced !== filters.q) update({ q: debounced });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);

  const minute = Math.floor(now / 60_000) * 60_000;
  const emails = useEmails(filtersToQuery(filters, minute));
  const active =
    filtersToSearch({
      ...filters,
      page: 1,
      range: DEFAULT_FILTERS.range,
      sort: DEFAULT_FILTERS.sort,
    }).toString() !== "";

  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <SegmentedControl<"all" | "legitimate" | "spam">
          aria-label="ML label"
          value={filters.label ?? "all"}
          onChange={(v) => update({ label: v === "all" ? null : v })}
          options={[
            { value: "all", label: "All" },
            { value: "legitimate", label: "Legitimate" },
            { value: "spam", label: "Spam" },
          ]}
        />
        <div className="w-40">
          <Select
            size="md"
            aria-label="Risk level"
            value={filters.risk ?? ANY}
            onChange={(v) => update({ risk: v === ANY ? null : (v as Filters["risk"]) })}
            options={[
              { value: ANY, label: "Any risk" },
              { value: "high", label: "High risk" },
              { value: "medium", label: "Medium risk" },
              { value: "low", label: "Low risk" },
            ]}
          />
        </div>
        <div className="w-44">
          <Select
            size="md"
            aria-label="Likely phishing"
            value={filters.phishing === null ? ANY : filters.phishing ? "yes" : "no"}
            onChange={(v) => update({ phishing: v === ANY ? null : v === "yes" })}
            options={[
              { value: ANY, label: "Phishing: any" },
              { value: "yes", label: "Likely phishing" },
              { value: "no", label: "Not flagged" },
            ]}
          />
        </div>
        <div className="w-44">
          <Select
            size="md"
            aria-label="Status"
            value={filters.status ?? ANY}
            onChange={(v) => update({ status: v === ANY ? null : (v as Filters["status"]) })}
            options={[
              { value: ANY, label: "Any status" },
              ...Object.entries(STATUS_TEXT).map(([value, label]) => ({ value, label })),
            ]}
          />
        </div>
        <div className="min-w-[220px] flex-1">
          <TextField
            size="md"
            aria-label="Search sender or subject"
            placeholder="Search sender or subject"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            clearable
            onClear={() => setSearch("")}
            maxLength={200}
          />
        </div>
        {active && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setParams(filtersToSearch({ ...DEFAULT_FILTERS, range: filters.range }))}
          >
            Clear filters
          </Button>
        )}
      </div>

      <Panel
        title="Emails"
        description={
          emails.data
            ? `${formatInt(emails.data.total)} match${emails.data.total === 1 ? "" : "es"}`
            : "Loading…"
        }
        bodyClassName="!px-0 !pb-0"
        testId="emails-panel"
      >
        {emails.isError ? (
          <ErrorState error={emails.error} onRetry={() => void emails.refetch()} />
        ) : emails.isPending ? (
          <div className="flex flex-col gap-2 px-4 pb-4">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} height={40} />
            ))}
          </div>
        ) : emails.data.items.length === 0 ? (
          <EmptyState
            bare
            title="No emails match"
            text={
              active
                ? "Try removing a filter."
                : "Emails appear here once they are submitted to the API."
            }
          />
        ) : (
          <>
            <EmailTable
              emails={emails.data.items}
              now={now}
              sort={filters.sort}
              onSort={(s) => update({ sort: s as NonNullable<EmailListQuery["sort"]> })}
            />
            <div className="border-t border-line px-4 py-3">
              <Pagination
                page={filters.page}
                total={emails.data.total}
                pageSize={filters.pageSize}
                onPageChange={(page) => update({ page })}
                pageSizes={[20, 50, 100]}
                onPageSizeChange={(pageSize) => update({ pageSize })}
                disabled={emails.isFetching && emails.isPlaceholderData}
              />
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
