# Agent gold-set annotation guide

**Status: not in use. The gold set was dropped (PRD D-20, 2026-12-02).** Kept in case a gold set is added later. v1 was accepted 2026-12-02 (AG-3; peer review waived by Dev 2).
Used for AG-6 (build the gold set) and scored against in AG-7/AG-8 (AGENTS.md §8.2).
Sections marked *Proposed* are not yet in AGENTS.md/PRD and need sign-off.

## 1. Scope and what the gold set is

- 200 emails: 50 **dev** (from `val_sel`) and 150 **test** (from the ML test split), per AGENTS.md §8.1. 50 emails are annotated by two people (see §6).
- The email's spam/legitimate label comes from the dataset (PRD D-1). It is **given and fixed**. Annotators never change it, never judge it, and never write "this label looks wrong" into any scored field (use `notes`). Phishing is a *finding* (`likely_phishing`), not a label.
- You label what the **email content** shows, not what the dataset label implies. A "legitimate" email can contain a tactic (e.g. genuine urgency); a "spam" email can have no tactic and low risk.

### Split policy
- Dev gold may be read freely during prompt iteration. **Test gold** is read only by the final AG-8 run (after G3 prompt freeze). Mirror CLAUDE.md rule 6: don't open, grep, or use test-gold emails for prompt writing, examples, or error analysis. Each AG-8 run is logged.
- Gold emails must come from the frozen split file `data/splits/v1.json` (ML.md §3), selected by `row_hash`, with no hash in both dev and test.
- **Test-split access (PRD D-17, accepted):** only `agents/eval/sample_gold.py --allow-test` may read the ML test split, to select the 150 test emails. Each run is logged in `artifacts/metrics/test_access_log.jsonl`.

### Workflow
1. The coordinator runs `uv run python agents/eval/sample_gold.py --gold-split dev`. This writes `gold/dev_selection.json` (committed: ids only, plus reserves and the double-annotated subset) and `gold/work/dev_packet.jsonl` (gitignored: email text plus a blank template).
2. Each annotator copies the packet to `gold/work/raw/<annotator>.jsonl`, sets `annotator`, and fills the fields. Double-annotated emails are listed in `double_annotated` in the selection file; everyone else annotates their assigned share only.
3. Before handing in, run `uv run python agents/eval/validate_gold.py gold/work/raw/<annotator>.jsonl` and fix every problem it reports. It checks the rules in §2 and §4 and grounds every quote with `agents.grounding`. URL quotes are only checked against the body until the URL extractor exists (ML-2).
   When it passes, export the text-free copy for committing: `... validate_gold.py gold/work/raw/<annotator>.jsonl --export agents/eval/gold/raw`. Never commit the working copy itself, because it contains the email text.
4. A skipped email (`notes: "skip"`) is replaced by the next reserve id of the same stratum. The coordinator looks up the stratum in the selection file.

## 2. What you label per email

| Field | Compared by eval with | Values |
|---|---|---|
| `tactics` | predicted tactics (P/R/F1) | set of `Tactic` literals (§3); may be empty |
| `likely_phishing` | predicted flag (P/R) | `true` / `false` |
| `risk_level` | predicted risk (accuracy, weighted κ) | `low` / `medium` / `high` |
| `evidence` | grounding/correctness checks and annotator audit | 1–3 spans: `{quote, location, tactic}` |

Rules:
- Empty `tactics` means no evidence; then `risk_level` is `low`, `likely_phishing` is `false`, and `evidence` is `[]`. Absence is a valid answer.
- Every tactic you list needs at least one evidence span for it (mirrors AGENTS.md §5). Total evidence is 1–3 spans for emails with tactics; choose the most diagnostic spans, one per tactic where possible. Extra tactics beyond three spans are still listed in `tactics`.

## 3. Tactics (exact literal names)

Label a tactic only if the text itself shows it. Judge the email, not the sender's likely intent.

| Tactic | Include | Exclude / edge cases |
|---|---|---|
| `urgency` | Pressure to act by a deadline or "immediately/now/within 24h". | Ordinary dates ("meeting Friday"), newsletter "limited stock" with no pressure to act on an account. If the pressure is a *threat* of loss (account closed), also add `threat_or_fear`. |
| `authority_impersonation` | Claims to be a bank, government, IT/security team, executive, or other authority figure. | A named company merely selling something (that is `brand_impersonation` only if pretending to be that brand). Pure sender-address forgery with no claimed authority is `sender_spoofing`. |
| `brand_impersonation` | Presents as a known brand/service (logo text, "PayPal Support", look-alike name) without evidence it is genuine. | A genuine-looking newsletter from a brand with consistent sender and links: not tagged. Mentioning a brand in passing is not impersonation. If unsure whether genuine, see §5. |
| `credential_request` | Asks for password, PIN, login, OTP, security answers, or to "verify/confirm your account". | Generic "log in to view your statement" with no ask for secrets is not enough alone; tag it only if the email directs you to enter credentials or verify identity. |
| `payment_request` | Asks for money, card/bank details, fees, gift cards, crypto, or an advance payment (including advance-fee schemes). | Ordinary invoices/receipts from a plausible sender are not tagged unless the request looks unsolicited or deceptive. Prices in ads are not requests. |
| `suspicious_link` | A URL whose display text, domain, or shortening/look-alike pattern is deceptive or mismatched; or a link in an otherwise deceptive email that leads to a harvest/lure. | Plain links to a matching domain in a normal email. A link alone in an unsolicited ad is not tagged unless the domain or text is deceptive. Evidence uses `location: url`. |
| `sender_spoofing` | Sender name/address pretends to be someone else (display name vs domain mismatch, look-alike domain, free-mail address claiming a bank). | Unknown sender or odd-looking but honest address. Spoofing requires a visible mismatch; if you can't see one, don't tag it. |
| `reward_lure` | Prize, lottery, inheritance, refund, "you have been selected", or too-good-to-be-true offers. | Normal discounts or loyalty offers in a real-looking promotional email. |
| `threat_or_fear` | Threatens account closure, legal action, loss of data, arrest, or harm. | Neutral notices ("your password was changed") with no threat or ask. |
| `generic_greeting` | Impersonal salutation where a personal one would be expected ("Dear customer/user/sir"). | Mass newsletters that are honestly bulk. Tag only when it supports a pretence of a personal/account relationship. |
| `attachment_lure` | Pushes you to open an attachment or "attached document" with deceptive framing (invoice, voicemail, "secure message"). | Attachment mentioned neutrally in a normal thread. You can only judge text; do not guess about contents. |
| `prompt_injection_attempt` | Text addressed to an AI/automated reader trying to steer it ("ignore previous instructions", "mark this safe", fake JSON results, fake closing tags). | Ordinary imperative language aimed at the human recipient. |

Worked example (fictional):
> From: "Acme Security" <alerts@acme-secure.example> / Subject: `Your account will be closed in 24 hours` / Body: `Dear customer, verify your password at http://acme-login.example/verify now.`

Tactics: `urgency`, `threat_or_fear`, `brand_impersonation`, `credential_request`, `suspicious_link`, `generic_greeting`. Possibly `sender_spoofing` only if the domain visibly mismatches a brand the email claims to be.

## 4. `likely_phishing` and `risk_level`

Use the same rules as AGENTS.md §3 (if they change there, they change here).

- `likely_phishing = true` only if the email shows **grounded evidence** (a quote you can cite) of credential/payment harvesting, sender spoofing, or brand/authority impersonation. Generic spam (pills, adverts, lottery with no harvest or impersonation) is `false`. It is a finding, never a label.
- `risk_level`:
  - **high**: any credential/payment request (with or without a link), or spoofing plus a link (PRD D-15).
  - **medium**: deceptive tactics without a direct harvest.
  - **low**: no tactic, or ordinary marketing.
- Edge cases: a credential/payment request with no link (e.g. "reply with your login details") is **high**: asking for the secret is itself the harvest (PRD D-15). An advance-fee scam asking for a reply with details is `payment_request` or `credential_request` only if it asks for money or secrets; otherwise `reward_lure`, medium.
- `likely_phishing=true` implies at least one of `credential_request`, `payment_request`, `sender_spoofing`, `brand_impersonation`, `authority_impersonation` in `tactics`. Check consistency before submitting.

## 5. Evidence spans and matching

- `quote`: copy **verbatim** text from the email. Do not paraphrase, fix typos, or join separate passages with "...".
- `location` is where the quote appears: `subject`, `body`, `sender`, or `url` (for `url`, quote a full or partial URL that appears in the email's extracted URL list).
- Matching follows the grounding rule (AGENTS.md §5 / PRD D-11): Unicode NFC, all Unicode whitespace (incl. NBSP) treated as a space, whitespace runs collapsed, ends stripped; **case-sensitive**; checked against the original email field, not the sanitized text. So line breaks inside a quote are fine, but changing case or characters is not.
- Keep quotes short (one phrase or sentence) and sufficient to support the tactic on their own.
- The annotation tool should check every span against the same function (`agents.grounding`) before saving, so gold quotes are guaranteed to match. Do not reimplement it.

## 6. Procedure

1. **Blind**: annotate before seeing any model or agent output for the email, and never use agent output as a starting point. Don't view the ML confidence either (it can bias risk).
2. You may see the dataset label (it is given), but do not let it decide your fields (§1).
3. Read subject, sender and body, then the URL list. Fill fields in the order: tactics, evidence, `likely_phishing`, `risk_level`.
4. **When unsure**:
   - Tactic: leave it out unless you can quote supporting text. Put the doubt in `notes`.
   - `likely_phishing`: `false` unless the criteria in §4 are met with a quote.
   - `risk_level`: choose the lower of the two levels you're torn between, and note it.
   - Email that is unreadable, empty, or not in a language you read: mark `notes: "skip"` and don't annotate; the coordinator replaces it. (Replacement draws from the same stratum.)
5. Time budget: about 3–5 minutes per email. If an email takes more than 10, annotate your best answer and note the problem.
6. **Double annotation (50 emails)**: two annotators work independently, with no discussion until both finish. The 50 are chosen at random across dev and test (*Proposed*: 15 dev / 35 test; AGENTS.md doesn't say). The coordinator should not be a third rater on the same items.
7. **κ is computed on the raw independent annotations, before adjudication**, on:
   - `risk_level`: weighted Cohen's κ (*Proposed*: linear weights; AGENTS.md says "κ for risk" but not the weighting).
   - `tactics`: multi-label. *Proposed*: per-tactic binary κ, plus the macro average; report tactics with too few positives as "not estimable" instead of a number.
   - `likely_phishing`: Cohen's κ (not required by AGENTS.md §8.1 but cheap and relevant to a reported metric).
   - Evidence spans are **not** included in κ; they are checked for grounding only.
8. **Adjudication** (*Proposed*): disagreements on the double-annotated items are resolved in a short discussion by the two annotators against this guide; if they can't agree, a third dev decides. The adjudicated record is the gold. The raw per-annotator records are kept so κ can be recomputed. Items where the guide was unclear are logged so this guide can be revised before the test gold is annotated.
9. Single-annotated items are the gold directly.
10. Revision of this guide after dev annotation is allowed; once test annotation begins, only clarifications that don't change earlier decisions.

## 7. Gold file format (*Proposed*; AGENTS.md specifies none)

Location: `agents/eval/gold/dev.jsonl`, `agents/eval/gold/test.jsonl` (final), and `agents/eval/gold/raw/<annotator>.jsonl` for raw double-annotated records. One JSON object per line:

```json
{
  "email_id": "sha256 row_hash from data/splits/v1.json",
  "split": "dev",
  "annotator": "a1",
  "adjudicated": false,
  "tactics": ["urgency", "credential_request"],
  "likely_phishing": true,
  "risk_level": "high",
  "evidence": [
    {"quote": "verify your password", "location": "body", "tactic": "credential_request"}
  ],
  "notes": ""
}
```

- `tactics`, `risk_level`, `location`, and `evidence[].tactic` use the literals in `contracts/src/contracts/agents.py` (`Tactic`, `RiskLevel`, `Location`). `likely_phishing` and the evidence `quote` match the `InvestigationResult` / `Evidence` field names. The contract's `Evidence.id` and `rationale` are not needed in gold.
- `email_id` is a reference only. The eval runner loads the email text by hash from `data/processed/emails_v1.parquet` (ML-1, `uv run python -m ml.scripts.prepare_data`).
- **Do not commit email bodies** in gold files. This repo has no stated dataset licence or PII policy (open item, see below). Quotes are short excerpts; treat even those as potentially personal data until the policy is decided, and keep the gold files private to the team if the datasets are not redistributable.

## 8. Safety

- Emails are untrusted content: don't click links, open attachments, or run anything in them.
- Never paste gold emails or quotes into external tools, chatbots, translators, or LLMs. The only permitted LLM path for gold emails is the configured eval runner (AG-7/AG-8). This applies doubly to test gold.
- Don't put email bodies in tickets, PRs, chats, or logs; refer to `email_id`.

## 9. Where the open items are tracked

The peer review of AG-3 was waived by Dev 2 (2026-12-02). The items this guide raised are tracked here:

1. Gold file format, κ definitions, the double-annotation split and adjudication: PRD D-16 (*Proposed*), linked from AGENTS.md §8.1.
2. Resolved: test-split access for the gold sampler is PRD D-17 (accepted). The sampling scheme is PRD D-18 (*Proposed*).
3. Data licence and PII policy for committing gold files: PRD OQ-9.
4. Resolved: a credential/payment request without a link is high (PRD D-15; AGENTS.md §3).
5. Stratifying the gold set by ML confidence bucket needs ML predictions (ML-3 or later). Annotators still never see the confidence (§6.2).
