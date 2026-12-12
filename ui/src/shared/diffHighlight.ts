import type { CSSProperties } from "react";
import { refractor } from "refractor/all";
import { codeTheme } from "./codeTheme";
import type { DiffRow } from "./diff";
import { languageForPath } from "./language";

export interface Token {
  text: string;
  style?: CSSProperties;
}

export type DiffTokens = Map<DiffRow, Token[]>;

interface HastNode {
  type: string;
  value?: string;
  properties?: { className?: unknown };
  children?: HastNode[];
}

const MAX_SEGMENT_CHARS = 100_000;

const theme = codeTheme as Record<string, CSSProperties | undefined>;
const styleCache = new Map<string, CSSProperties>();

function styleFor(classes: string[]): CSSProperties | undefined {
  if (classes.length === 0) return undefined;
  const key = classes.join(" ");
  const cached = styleCache.get(key);
  if (cached) return cached;
  const style: CSSProperties = Object.assign({}, ...classes.map((c) => theme[c]));
  styleCache.set(key, style);
  return style;
}

function toLines(root: HastNode): Token[][] {
  const lines: Token[][] = [[]];
  const walk = (node: HastNode, classes: string[]) => {
    if (node.type === "text") {
      const style = styleFor(classes);
      (node.value ?? "").split("\n").forEach((part, i) => {
        if (i > 0) lines.push([]);
        if (part) lines[lines.length - 1].push(style ? { text: part, style } : { text: part });
      });
      return;
    }
    const own = node.properties?.className;
    const next = Array.isArray(own) ? [...classes, ...own.filter((c): c is string => typeof c === "string")] : classes;
    node.children?.forEach((child) => walk(child, next));
  };
  walk(root, []);
  return lines;
}

function tokenize(rows: DiffRow[], language: string): Token[][] | null {
  if (rows.length === 0) return null;
  const text = rows.map((r) => r.content).join("\n");
  if (text.length > MAX_SEGMENT_CHARS) return null;
  try {
    return toLines(refractor.highlight(text, language) as HastNode);
  } catch {
    return null;
  }
}

function highlightSegment(segment: DiffRow[], language: string, out: DiffTokens) {
  const oldRows = segment.filter((r) => r.type !== "add");
  const newRows = segment.filter((r) => r.type !== "del");
  const oldLines = tokenize(oldRows, language);
  const newLines = tokenize(newRows, language);
  oldRows.forEach((row, i) => {
    if (row.type === "del" && oldLines?.[i]) out.set(row, oldLines[i]);
  });
  newRows.forEach((row, i) => {
    if (newLines?.[i]) out.set(row, newLines[i]);
  });
}

export function highlightDiff(rows: DiffRow[], path: string): DiffTokens {
  const out: DiffTokens = new Map();
  let language = languageForPath(path);
  let segment: DiffRow[] = [];
  const flush = () => {
    if (segment.length > 0 && language !== "text" && refractor.registered(language)) {
      highlightSegment(segment, language, out);
    }
    segment = [];
  };
  for (const row of rows) {
    if (row.type === "hunk" || row.type === "file-header") {
      flush();
      if (row.type === "file-header") language = languageForPath(row.content);
    } else {
      segment.push(row);
    }
  }
  flush();
  return out;
}
