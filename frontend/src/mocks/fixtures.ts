/**
 * MOCK fixtures for local development (VITE_USE_MOCKS=true). Every sender, subject and body here is
 * invented, uses reserved example domains, and is NOT project data. The numbers they produce are
 * not results (CLAUDE.md rule 9); the UI shows a MOCK banner whenever these are served.
 */
import type {
  AgentRunMeta,
  EmailDetail,
  EmailStatus,
  EmailSummary,
  Evidence,
  ExplanationResult,
  InvestigationResult,
  Label,
  MetricsReport,
  ModelInfo,
  RiskLevel,
} from "@/api/types";

export const MOCK_MODEL_VERSION = "mock-lr-text-00000000-mock000";

type Kind =
  | "credential"
  | "invoice"
  | "bulk"
  | "lowconf_legit"
  | "routed_out"
  | "investigating"
  | "explaining"
  | "failed"
  | "received";

type Template = {
  sender: string;
  subject: string;
  body: string;
  label: Label | null;
  confidence: number | null;
  status: EmailStatus;
  risk: RiskLevel | null;
  phishing: boolean | null;
  investigation?: InvestigationResult;
  explanation?: ExplanationResult;
};

const CREDENTIAL_BODY = `Dear user,

Your mailbox has reached 98% of its storage limit. Incoming messages will be rejected within 24 hours.

To keep your account active, verify your login details at http://mail-quota.example/verify-login and confirm your password.

Failure to verify will result in permanent suspension of your account.

IT Helpdesk`;

const INVOICE_BODY = `Hello,

Please find the overdue invoice #INV-20931 for consulting services. Our bank details changed this month, so wire the outstanding balance of $4,870.00 to the new account below today to avoid a late fee.

Account: 0000 1111 2222
Reference: INV-20931

Regards,
Accounts Receivable`;

const BULK_BODY = `MEGA SALE!!! Up to 80% off everything this weekend only.

Click https://deals-galore.example/sale to claim your exclusive discount code. Limited stock!!!

Unsubscribe: https://deals-galore.example/unsub`;

const LEGIT_BODY = `Hi team,

Reminder that the sprint review moves to Thursday at 15:00 in room 4B. Please add your demo items to the shared agenda before Wednesday evening.

Thanks,
Priya`;

const LOWCONF_BODY = `Hi,

Your package from the campus bookstore is ready for pickup. Bring your student card to the front desk between 9:00 and 17:00. Track it at https://bookstore.example.edu/orders.

Campus Bookstore`;

function ev(
  id: string,
  tactic: Evidence["tactic"],
  quote: string,
  rationale: string,
  location: Evidence["location"] = "body",
): Evidence {
  return { id, tactic, quote, location, rationale };
}

const CREDENTIAL_INV: InvestigationResult = {
  risk_level: "high",
  likely_phishing: true,
  tactics: ["credential_request", "urgency", "suspicious_link", "threat_or_fear"],
  evidence: [
    ev(
      "e1",
      "credential_request",
      "verify your login details",
      "Asks the reader to enter account credentials.",
    ),
    ev(
      "e2",
      "credential_request",
      "confirm your password",
      "Directly requests the account password.",
    ),
    ev("e3", "urgency", "within 24 hours", "Creates a short deadline to rush the reader."),
    ev(
      "e4",
      "suspicious_link",
      "http://mail-quota.example/verify-login",
      "Login link on a domain unrelated to the sender's organisation.",
      "url",
    ),
    ev(
      "e5",
      "threat_or_fear",
      "permanent suspension of your account",
      "Threatens account loss to pressure the reader.",
    ),
  ],
  suspicious_elements: [
    {
      type: "url",
      value: "http://mail-quota.example/verify-login",
      reason: "Unencrypted login page on a look-alike domain.",
    },
    {
      type: "sender",
      value: "it-support@mail-quota.example",
      reason: "Display name claims IT Helpdesk; domain is not the organisation's.",
    },
  ],
  agent_assessment: "spam",
  summary:
    "Credential-harvesting message impersonating IT support, with a deadline and a login link.",
};
const CREDENTIAL_EXPL: ExplanationResult = {
  headline: "Likely phishing: asks for your password through an outside link",
  summary:
    "The model labelled this email spam. The investigation found a request for login details and a password, a 24-hour deadline, and a link to a domain that does not belong to the sender's organisation.",
  key_points: [
    {
      text: "It asks you to confirm your password, which IT teams do not request by email.",
      evidence_ids: ["e1", "e2"],
    },
    { text: "A short deadline and a suspension threat add pressure.", evidence_ids: ["e3", "e5"] },
    { text: "The login link points to an unrelated domain.", evidence_ids: ["e4"] },
  ],
  confidence_statement:
    "The ML model is confident (spam). Every point above is quoted from the email.",
};

const INVOICE_INV: InvestigationResult = {
  risk_level: "high",
  likely_phishing: true,
  tactics: ["payment_request", "urgency"],
  evidence: [
    ev(
      "e1",
      "payment_request",
      "wire the outstanding balance of $4,870.00 to the new account",
      "Requests a payment to changed bank details.",
    ),
    ev("e2", "urgency", "today to avoid a late fee", "Pressures an immediate transfer."),
  ],
  suspicious_elements: [
    {
      type: "phrase",
      value: "Our bank details changed this month",
      reason: "Changed bank details are a common invoice-fraud pattern.",
    },
  ],
  agent_assessment: "spam",
  summary: "Invoice fraud: urgent payment to changed bank details.",
};
const INVOICE_EXPL: ExplanationResult = {
  headline: "Likely invoice fraud: payment to new bank details",
  summary: "The email asks for an urgent transfer to a bank account it says has changed.",
  key_points: [
    { text: "Requests a wire transfer to a new account.", evidence_ids: ["e1"] },
    { text: "Demands payment today.", evidence_ids: ["e2"] },
  ],
  confidence_statement:
    "The ML model is fairly confident (spam). Verify bank changes by phone before paying.",
};

const BULK_INV: InvestigationResult = {
  risk_level: "low",
  likely_phishing: false,
  tactics: ["reward_lure", "urgency"],
  evidence: [
    ev("e1", "reward_lure", "Up to 80% off everything", "Discount lure typical of bulk marketing."),
    ev("e2", "urgency", "this weekend only", "Time pressure."),
  ],
  suspicious_elements: [],
  agent_assessment: "spam",
  summary: "Bulk promotional email; no credential or payment request.",
};
const BULK_EXPL: ExplanationResult = {
  headline: "Unsolicited marketing, not phishing",
  summary:
    "A promotional message with discount lures and time pressure. It does not ask for credentials or payment.",
  key_points: [{ text: "Large discount and a weekend-only deadline.", evidence_ids: ["e1", "e2"] }],
  confidence_statement: "The ML model is confident (spam).",
};

const LOWCONF_INV: InvestigationResult = {
  risk_level: "low",
  likely_phishing: false,
  tactics: [],
  evidence: [],
  suspicious_elements: [],
  agent_assessment: "legitimate",
  summary: "Routine pickup notice; no manipulation tactics found.",
};
const LOWCONF_EXPL: ExplanationResult = {
  headline: "Looks like a routine notice",
  summary:
    "The model was unsure, so the agents checked it. They found no pressure tactics, credential requests or suspicious links.",
  key_points: [],
  confidence_statement:
    "The ML model had low confidence (legitimate); the investigation found nothing suspicious.",
};

const TEMPLATES: Record<Kind, Template> = {
  credential: {
    sender: '"IT Helpdesk" <it-support@mail-quota.example>',
    subject: "Action required: mailbox storage full",
    body: CREDENTIAL_BODY,
    label: "spam",
    confidence: 0.97,
    status: "completed",
    risk: "high",
    phishing: true,
    investigation: CREDENTIAL_INV,
    explanation: CREDENTIAL_EXPL,
  },
  invoice: {
    sender: "Accounts <billing@vendor-payments.example>",
    subject: "Overdue invoice INV-20931 – payment today",
    body: INVOICE_BODY,
    label: "spam",
    confidence: 0.88,
    status: "completed",
    risk: "high",
    phishing: true,
    investigation: INVOICE_INV,
    explanation: INVOICE_EXPL,
  },
  bulk: {
    sender: "Deals Galore <news@deals-galore.example>",
    subject: "MEGA SALE – 80% off this weekend",
    body: BULK_BODY,
    label: "spam",
    confidence: 0.99,
    status: "completed",
    risk: "low",
    phishing: false,
    investigation: BULK_INV,
    explanation: BULK_EXPL,
  },
  lowconf_legit: {
    sender: "Campus Bookstore <orders@bookstore.example.edu>",
    subject: "Your order is ready for pickup",
    body: LOWCONF_BODY,
    label: "legitimate",
    confidence: 0.61,
    status: "completed",
    risk: "low",
    phishing: false,
    investigation: LOWCONF_INV,
    explanation: LOWCONF_EXPL,
  },
  routed_out: {
    sender: "Priya N <priya@team.example.org>",
    subject: "Sprint review moved to Thursday",
    body: LEGIT_BODY,
    label: "legitimate",
    confidence: 0.99,
    status: "classified",
    risk: null,
    phishing: null,
  },
  investigating: {
    sender: "Security Team <alerts@secure-login.example>",
    subject: "Unusual sign-in attempt detected",
    body: "We detected a sign-in from a new device. If this was not you, review activity at https://secure-login.example/review immediately.",
    label: "spam",
    confidence: 0.82,
    status: "investigating",
    risk: null,
    phishing: null,
  },
  explaining: {
    sender: "Prize Desk <winner@lucky-draw.example>",
    subject: "You have been selected!",
    body: "Congratulations! You have been selected to receive a $500 gift card. Reply with your full name and address to claim.",
    label: "spam",
    confidence: 0.93,
    status: "explaining",
    risk: null,
    phishing: null,
  },
  failed: {
    sender: "HR Portal <hr@benefits-update.example>",
    subject: "Update your benefits enrolment",
    body: "Open enrolment closes Friday. Log in to the benefits portal to review your selections.",
    label: "spam",
    confidence: 0.71,
    status: "agent_failed",
    risk: null,
    phishing: null,
  },
  received: {
    sender: "Newsletter <hello@weekly-digest.example>",
    subject: "This week in review",
    body: "Here are the five most-read articles this week.",
    label: null,
    confidence: null,
    status: "received",
    risk: null,
    phishing: null,
  },
};

// Deterministic PRNG so the mock dashboard looks the same on every load.
function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Subject/sender variants for generated rows (the body stays the template's). */
const VARIANTS: Partial<Record<Kind, { sender: string; subject: string }[]>> = {
  credential: [
    {
      sender: '"IT Helpdesk" <it-support@mail-quota.example>',
      subject: "Action required: mailbox storage full",
    },
    {
      sender: '"Account Services" <noreply@acct-verify.example>',
      subject: "Your password expires today",
    },
    {
      sender: '"Security" <security@login-check.example>',
      subject: "Verify your account to avoid suspension",
    },
  ],
  invoice: [
    {
      sender: "Accounts <billing@vendor-payments.example>",
      subject: "Overdue invoice INV-20931 – payment today",
    },
    {
      sender: "Finance Desk <ap@supplier-billing.example>",
      subject: "Updated bank details for your next payment",
    },
  ],
  bulk: [
    {
      sender: "Deals Galore <news@deals-galore.example>",
      subject: "MEGA SALE – 80% off this weekend",
    },
    {
      sender: "Shop Weekly <offers@shopweekly.example>",
      subject: "Last chance: your coupon expires tonight",
    },
    {
      sender: "Travel Picks <hello@cheap-flights.example>",
      subject: "Flights from $19 – book now",
    },
  ],
  lowconf_legit: [
    {
      sender: "Campus Bookstore <orders@bookstore.example.edu>",
      subject: "Your order is ready for pickup",
    },
    {
      sender: "Parcel Service <track@parcels.example.com>",
      subject: "Delivery scheduled for tomorrow",
    },
  ],
};

const LEGIT_SENDERS = [
  "Priya N <priya@team.example.org>",
  "Library <no-reply@library.example.edu>",
  "Sam Ortiz <sam@partner.example.com>",
  "Calendar <calendar@team.example.org>",
  "Course Staff <cs101@uni.example.edu>",
];
const LEGIT_SUBJECTS = [
  "Sprint review moved to Thursday",
  "Your library loan is due",
  "Notes from today's call",
  "Invitation: design sync",
  "Assignment 3 released",
];

function uuid(n: number): string {
  return `00000000-0000-4000-8000-${n.toString(16).padStart(12, "0")}`;
}

type Row = { summary: EmailSummary; kind: Kind; sender: string; subject: string };

function buildRows(now: number): Row[] {
  const rand = mulberry32(42);
  const rows: Row[] = [];
  const hour = 3600_000;
  // A handful of fixed rows first so every state is near the top of the list.
  const pinned: Kind[] = [
    "received",
    "investigating",
    "explaining",
    "failed",
    "credential",
    "invoice",
    "lowconf_legit",
    "bulk",
    "routed_out",
  ];
  pinned.forEach((kind, i) => rows.push(makeRow(rows.length, kind, now - (i * 7 + 2) * 60_000)));
  // Then a day of traffic with a daytime bump, and a thinner tail back 30 days.
  for (let i = 0; i < 160; i++) {
    const t = i < 120 ? now - rand() * 24 * hour : now - (1 + rand() * 29) * 24 * hour;
    const r = rand();
    const kind: Kind =
      r < 0.5
        ? "routed_out"
        : r < 0.62
          ? "lowconf_legit"
          : r < 0.82
            ? "bulk"
            : r < 0.92
              ? "credential"
              : r < 0.97
                ? "invoice"
                : "failed";
    rows.push(makeRow(rows.length, kind, t, rand));
  }
  return rows.sort((a, b) => b.summary.created_at.localeCompare(a.summary.created_at));
}

function makeRow(n: number, kind: Kind, t: number, rand?: () => number): Row {
  const tpl = TEMPLATES[kind];
  let { sender, subject } = tpl;
  let confidence = tpl.confidence;
  if (rand && kind === "routed_out") {
    sender = LEGIT_SENDERS[Math.floor(rand() * LEGIT_SENDERS.length)] ?? sender;
    subject = LEGIT_SUBJECTS[Math.floor(rand() * LEGIT_SUBJECTS.length)] ?? subject;
  } else if (rand && VARIANTS[kind]) {
    const v = VARIANTS[kind][Math.floor(rand() * VARIANTS[kind].length)];
    if (v) ({ sender, subject } = v);
  }
  if (rand && confidence !== null)
    confidence = Math.min(0.999, Math.max(0.5, confidence + (rand() - 0.5) * 0.08));
  return {
    kind,
    sender,
    subject,
    summary: {
      id: uuid(n + 1),
      created_at: new Date(t).toISOString(),
      sender,
      subject,
      label: tpl.label,
      confidence,
      risk_level: tpl.risk,
      likely_phishing: tpl.phishing,
      status: tpl.status,
    },
  };
}

function meta(
  agent: AgentRunMeta["agent"],
  status: AgentRunMeta["status"],
  extra: Partial<AgentRunMeta> = {},
): AgentRunMeta {
  return {
    agent,
    status,
    prompt_version: agent === "investigation" ? "investigation@v2" : "explanation@v1",
    llm_model: "mock-llm",
    attempts: 1,
    grounding_rejected: 0,
    latency_ms: agent === "investigation" ? 2140 : 1310,
    input_tokens: agent === "investigation" ? 1820 : 940,
    output_tokens: agent === "investigation" ? 410 : 220,
    cost_usd: 0,
    error: null,
    ...extra,
  };
}

export function buildDetail(row: Row): EmailDetail {
  const tpl = TEMPLATES[row.kind];
  const s = row.summary;
  const urls = [...tpl.body.matchAll(/https?:\/\/[^\s]+/g)].map((m) => {
    const url = m[0];
    const domain = new URL(url).hostname;
    return {
      url,
      domain,
      is_ip_host: false,
      is_shortener: false,
      has_at_symbol: false,
      num_subdomains: 0,
      tld: domain.split(".").pop() ?? "",
    };
  });
  const senderDomain = /@([^>\s]+)/.exec(row.sender)?.[1] ?? null;
  const routedOut = row.kind === "routed_out";
  const running = s.status === "investigating" || s.status === "explaining";
  const failed = s.status === "agent_failed";
  return {
    id: s.id,
    status: s.status,
    created_at: s.created_at,
    updated_at: s.created_at,
    email: {
      sender: row.sender,
      subject: row.subject,
      body: tpl.body,
      receiver: "you@inbox.example",
      date: s.created_at,
    },
    classification:
      s.label === null || s.confidence === null
        ? null
        : {
            label: s.label,
            confidence: s.confidence,
            probabilities:
              s.label === "spam"
                ? { spam: s.confidence, legitimate: 1 - s.confidence }
                : { legitimate: s.confidence, spam: 1 - s.confidence },
            model_version: MOCK_MODEL_VERSION,
            latency_ms: 4.2,
            relevant_features: [
              {
                name: "num_urls",
                value: urls.length,
                contribution: urls.length ? 0.42 : -0.1,
                source: "url",
              },
              {
                name: "tfidf:verify",
                value: 0.31,
                contribution: s.label === "spam" ? 0.35 : -0.05,
                source: "text",
              },
              { name: "uppercase_ratio", value: 0.04, contribution: 0.12, source: "structure" },
              { name: "sender_freemail", value: false, contribution: -0.08, source: "sender" },
            ],
          },
    features:
      s.status === "received"
        ? null
        : {
            urls,
            num_urls: urls.length,
            sender_domain: senderDomain,
            sender_display_name: /^"?([^"<]+?)"?\s*</.exec(row.sender)?.[1] ?? null,
            display_name_domain_mismatch: row.kind === "credential",
            is_freemail_sender: false,
            body_length: tpl.body.length,
            uppercase_ratio: 0.04,
            exclamation_count: (tpl.body.match(/!/g) ?? []).length,
            urgency_terms: row.kind === "credential" ? ["within 24 hours"] : [],
            credential_terms: row.kind === "credential" ? ["password", "login"] : [],
            money_terms: row.kind === "invoice" ? ["invoice", "wire"] : [],
            has_html: false,
          },
    routing:
      s.status === "received"
        ? null
        : {
            run_agents: !routedOut,
            reason: routedOut
              ? "high_confidence_legitimate"
              : s.label === "spam"
                ? "suspicious_label"
                : "low_confidence",
            threshold: 0.95,
          },
    investigation: tpl.investigation
      ? { result: tpl.investigation, meta: meta("investigation", "succeeded") }
      : failed
        ? {
            result: null,
            meta: meta("investigation", "failed", {
              attempts: 3,
              error: "llm_error: http_429",
              input_tokens: 0,
              output_tokens: 0,
            }),
          }
        : s.status === "explaining"
          ? {
              result: {
                ...BULK_INV,
                summary: "Prize lure asking for personal details.",
                evidence: [ev("e1", "reward_lure", "receive a $500 gift card", "Prize lure.")],
                tactics: ["reward_lure"],
                risk_level: "medium",
              },
              meta: meta("investigation", "succeeded"),
            }
          : { result: null, meta: null },
    explanation: tpl.explanation
      ? { result: tpl.explanation, meta: meta("explanation", "succeeded") }
      : { result: null, meta: running ? null : null },
  };
}

export type MockDb = { rows: Row[] };
export function createDb(now: number = Date.now()): MockDb {
  return { rows: buildRows(now) };
}

export const MOCK_MODEL: ModelInfo = {
  model_version: MOCK_MODEL_VERSION,
  family: "logistic_regression",
  feature_set: "text",
  labels: ["legitimate", "spam"],
  trained_at: "2026-12-01T00:00:00Z",
  git_sha: "mock000",
  data_sha256: "mock",
  split_sha256: "mock",
  routing_legit_threshold: 0.95,
};

/** ML evaluation has not been run yet, so every section is null and the UI says "not yet available". */
export const MOCK_METRICS: MetricsReport = {
  model_comparison: null,
  training_size: null,
  test_report: null,
  feature_analysis: null,
  error_analysis: null,
};
