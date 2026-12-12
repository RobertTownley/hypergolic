import type { DiffRow } from "./diff";

export type CharRange = [start: number, end: number];

export type WordChanges = Map<DiffRow, CharRange[]>;

const MAX_CELLS = 40_000;
const MIN_SHARED = 0.5;

function words(text: string): string[] {
  return text.match(/\w+|\s+|[^\w\s]/g) ?? [];
}

function commonMask(a: string[], b: string[]): [boolean[], boolean[]] | null {
  if (a.length * b.length > MAX_CELLS) return null;
  const width = b.length + 1;
  const table = new Uint16Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i * width + j] =
        a[i] === b[j]
          ? table[(i + 1) * width + j + 1] + 1
          : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
    }
  }
  const keepA = a.map(() => false);
  const keepB = b.map(() => false);
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      keepA[i++] = true;
      keepB[j++] = true;
    } else if (table[(i + 1) * width + j] >= table[i * width + j + 1]) {
      i++;
    } else {
      j++;
    }
  }
  return [keepA, keepB];
}

function sharedChars(tokens: string[], keep: boolean[]): number {
  return tokens.reduce((n, t, i) => (keep[i] && t.trim() ? n + t.length : n), 0);
}

function ranges(tokens: string[], keep: boolean[]): CharRange[] {
  const out: CharRange[] = [];
  let pos = 0;
  tokens.forEach((t, i) => {
    const end = pos + t.length;
    if (!keep[i]) {
      const last = out[out.length - 1];
      if (last && last[1] === pos) last[1] = end;
      else out.push([pos, end]);
    }
    pos = end;
  });
  return out;
}

function pair(del: DiffRow, add: DiffRow, out: WordChanges) {
  const a = words(del.content);
  const b = words(add.content);
  const mask = commonMask(a, b);
  if (!mask) return;
  const [keepA, keepB] = mask;
  const visible = (s: string) => s.replace(/\s/g, "").length;
  const longest = Math.max(visible(del.content), visible(add.content));
  if (longest === 0 || sharedChars(a, keepA) / longest < MIN_SHARED) return;
  const delRanges = ranges(a, keepA);
  const addRanges = ranges(b, keepB);
  if (delRanges.length) out.set(del, delRanges);
  if (addRanges.length) out.set(add, addRanges);
}

export function wordChanges(rows: DiffRow[]): WordChanges {
  const out: WordChanges = new Map();
  let i = 0;
  while (i < rows.length) {
    if (rows[i].type !== "del") {
      i++;
      continue;
    }
    const dels: DiffRow[] = [];
    const adds: DiffRow[] = [];
    while (i < rows.length && rows[i].type === "del") dels.push(rows[i++]);
    while (i < rows.length && rows[i].type === "add") adds.push(rows[i++]);
    if (dels.length === adds.length) dels.forEach((d, k) => pair(d, adds[k], out));
  }
  return out;
}
