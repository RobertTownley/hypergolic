export interface Section {
  title: string;
  level: number;
  /** 1-based, inclusive. */
  startLine: number;
  endLine: number;
}

const HEADING = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const FENCE = /^\s*(```|~~~)/;

/** Markdown headings as line ranges; a section runs until the next heading at its level or above. */
export function markdownSections(content: string): Section[] {
  const lines = content.replace(/\n$/, "").split("\n");
  const found: { title: string; level: number; line: number }[] = [];
  let inFence = false;
  lines.forEach((line, i) => {
    if (FENCE.test(line)) inFence = !inFence;
    if (inFence) return;
    const m = HEADING.exec(line);
    if (m) found.push({ title: m[2], level: m[1].length, line: i + 1 });
  });
  return found.map((h, i) => {
    const next = found.slice(i + 1).find((o) => o.level <= h.level);
    return { title: h.title, level: h.level, startLine: h.line, endLine: next ? next.line - 1 : lines.length };
  });
}
