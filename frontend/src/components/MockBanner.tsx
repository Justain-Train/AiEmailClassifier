/** Always visible while the mock API is on (DASHBOARD.md §4). */
export function MockBanner() {
  return (
    <div
      role="status"
      data-testid="mock-banner"
      className="flex items-center justify-center gap-2 border-b border-[rgb(245_180_98/0.25)] bg-[rgb(245_180_98/0.08)] px-4 py-1.5 text-xs text-[#f5b462]"
    >
      <strong className="font-semibold tracking-wide">MOCK DATA</strong>
      <span className="text-[#f5b462]/80">
        Invented emails from the mock API. These numbers are not project results.
      </span>
    </div>
  );
}
