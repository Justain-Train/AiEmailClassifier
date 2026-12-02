import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;
const base = {
  width: 16,
  height: 16,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.7,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

export const IconGrid = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <rect x="3" y="3" width="7" height="7" rx="1.5" />
    <rect x="14" y="3" width="7" height="7" rx="1.5" />
    <rect x="3" y="14" width="7" height="7" rx="1.5" />
    <rect x="14" y="14" width="7" height="7" rx="1.5" />
  </svg>
);
export const IconInbox = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M3 13h5l1.5 3h5L16 13h5" />
    <path d="M5 5h14l2 8v6H3v-6z" />
  </svg>
);
export const IconShield = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z" />
    <path d="M12 8v4" />
    <path d="M12 15.5v.01" />
  </svg>
);
export const IconAlert = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7.5v5" />
    <path d="M12 16v.01" />
  </svg>
);
export const IconChart = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M4 20V10" />
    <path d="M10 20V4" />
    <path d="M16 20v-7" />
    <path d="M21 20H3" />
  </svg>
);
export const IconSearch = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <circle cx="11" cy="11" r="6.5" />
    <path d="M20 20l-4-4" />
  </svg>
);
export const IconMail = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <rect x="3" y="5" width="18" height="14" rx="2" />
    <path d="M3.5 6.5l8.5 6.5 8.5-6.5" />
  </svg>
);
export const IconArrowLeft = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M19 12H5" />
    <path d="M11 6l-6 6 6 6" />
  </svg>
);
export const IconRefresh = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M20 11a8 8 0 10-2.3 5.7" />
    <path d="M20 5v6h-6" />
  </svg>
);
export const IconChevron = (p: P) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M9 6l6 6-6 6" />
  </svg>
);
export const IconLogo = (p: P) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true" {...p}>
    <rect x="1" y="1" width="22" height="22" rx="6" fill="var(--accent)" />
    <path
      d="M6 8.5l6 4.5 6-4.5"
      stroke="#0b0b10"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    <path d="M6 8.5V16h12V8.5" stroke="#0b0b10" strokeWidth="2" strokeLinejoin="round" />
  </svg>
);
