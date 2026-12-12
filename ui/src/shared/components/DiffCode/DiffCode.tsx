import { useMemo } from "react";
import type { DiffRow } from "@/shared/diff";
import { highlightDiff, type DiffTokens, type Token } from "@/shared/diffHighlight";
import { wordChanges, type CharRange, type WordChanges } from "@/shared/wordDiff";
import styles from "./DiffCode.module.css";

export interface DiffMarks {
  syntax: DiffTokens;
  words: WordChanges;
}

interface Piece extends Token {
  changed: boolean;
}

export function useDiffMarks(rows: DiffRow[], path = ""): DiffMarks {
  return useMemo(() => ({ syntax: highlightDiff(rows, path), words: wordChanges(rows) }), [rows, path]);
}

export function split(tokens: Token[], ranges: CharRange[]): Piece[] {
  const out: Piece[] = [];
  let pos = 0;
  let r = 0;
  for (const token of tokens) {
    let start = 0;
    while (start < token.text.length) {
      const at = pos + start;
      while (r < ranges.length && ranges[r][1] <= at) r++;
      const range = ranges[r];
      const changed = range !== undefined && range[0] <= at;
      const boundary = range === undefined ? Infinity : changed ? range[1] : range[0];
      const end = Math.min(token.text.length, boundary - pos);
      out.push({ text: token.text.slice(start, end), style: token.style, changed });
      start = end;
    }
    pos += token.text.length;
  }
  return out;
}

export function DiffCode({ row, marks }: { row: DiffRow; marks: DiffMarks }) {
  const line = marks.syntax.get(row);
  const ranges = marks.words.get(row);
  if (!line && !ranges) return <>{row.content}</>;
  const pieces = split(line ?? [{ text: row.content }], ranges ?? []);
  const mark = row.type === "add" ? styles.wordAdd : styles.wordDel;
  return (
    <>
      {pieces.map((p, i) => (
        <span key={i} style={p.style} className={p.changed ? mark : undefined}>
          {p.text}
        </span>
      ))}
    </>
  );
}
