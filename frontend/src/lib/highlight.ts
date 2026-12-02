import type { Evidence } from "@/api/types";

export type Segment = { text: string; evidenceIds: string[] };

/**
 * Split `body` into plain-text segments, marking where evidence quotes occur (location "body").
 * Every occurrence of every quote is marked; overlapping quotes merge into one segment carrying
 * all ids. Matching is exact and case-sensitive, like the grounding check; whitespace inside a
 * quote may match any run of whitespace in the body.
 */
export function highlightEvidence(body: string, evidence: Evidence[]): Segment[] {
  const marks: string[][] = Array.from({ length: body.length }, () => []);
  for (const ev of evidence) {
    if (ev.location !== "body") continue;
    const quote = ev.quote.trim();
    if (!quote) continue;
    const pattern = new RegExp(
      quote
        .split(/\s+/)
        .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
        .join("\\s+"),
      "g",
    );
    for (const m of body.matchAll(pattern)) {
      const start = m.index ?? 0;
      for (let i = start; i < start + m[0].length; i++) marks[i]?.push(ev.id);
    }
  }
  const segments: Segment[] = [];
  let current: Segment | null = null;
  for (let i = 0; i < body.length; i++) {
    const ids = marks[i] ?? [];
    const key = ids.join("|");
    if (current && current.evidenceIds.join("|") === key) {
      current.text += body[i];
    } else {
      current = { text: body[i] ?? "", evidenceIds: [...ids] };
      segments.push(current);
    }
  }
  return segments;
}
