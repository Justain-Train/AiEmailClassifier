# affectUI components (PRD D-19)

Copied unmodified from affectUI (free, MIT) on 2026-12-02 with:

```
npx shadcn@latest add https://www.affectui.com/r/<slug>.json
```

Do not edit these files. Our own components in `src/components/` wrap them. Theme changes go in
`src/index.css`, through the `--aui-*` tokens or the components' own `--ui-*` variables.

| File | affectUI item | Used by |
|---|---|---|
| badge.tsx | Badge | LabelBadge, RiskBadge, StatusPill, PhishingBadge, MockBadge |
| button.tsx | Button | actions, retry |
| card.tsx | Card | Panel, StatCard |
| skeleton.tsx | Skeleton | loading states |
| tooltip.tsx | Tooltip | (available) |
| text-field.tsx | Text Field | email search |
| spinner.tsx | Spinner | "Agents running…" |
| dialog.tsx | Dialog | (available) |
| select.tsx | Select | risk, phishing and status filters |
| segmented-control.tsx | Segmented Control | label filter, time range |
| empty-state.tsx | Empty State | EmptyState, ErrorState |
| pagination.tsx | Pagination | email list |

Pro items (Data Table, Stat Card, Usage Meter, Toaster, Command Menu) are **not** used. The table and stat
cards are our own components.
