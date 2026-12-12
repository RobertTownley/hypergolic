import type { BlockKind, BuildingBlock, CodeSelection } from "@/types/api";
import type { SourceFilter } from "@/store/catalogSlice";

export const KIND_ORDER: BlockKind[] = ["prompt", "role", "skill", "tool", "watcher", "workflow", "project", "sandbox"];

export const KIND_LABELS: Record<BlockKind, string> = {
  prompt: "Prompts",
  role: "Roles",
  skill: "Skills",
  tool: "Tools",
  watcher: "Watchers",
  workflow: "Workflows",
  project: "Projects",
  sandbox: "Sandboxes",
};

export interface CatalogFilter {
  query: string;
  kinds: BlockKind[];
  source: SourceFilter;
}

export interface BlockMatch {
  block: BuildingBlock;
  /** True when the query only matched the block's body, not its metadata. */
  contentOnly: boolean;
}

function matchesSource(block: BuildingBlock, source: SourceFilter): boolean {
  if (source === "mine") return !block.builtin;
  if (source === "builtin") return block.builtin;
  return true;
}

function metaText(block: BuildingBlock): string {
  return [block.id, block.name, block.description, block.origin, ...block.tags].join("\n").toLowerCase();
}

/** Blocks passing every filter, grouped in KIND_ORDER, metadata hits first. */
export function filterBlocks(blocks: BuildingBlock[], filter: CatalogFilter): Map<BlockKind, BlockMatch[]> {
  const terms = filter.query.toLowerCase().split(/\s+/).filter(Boolean);
  const groups = new Map<BlockKind, BlockMatch[]>();
  for (const kind of KIND_ORDER) {
    if (filter.kinds.length === 0 || filter.kinds.includes(kind)) groups.set(kind, []);
  }
  for (const block of blocks) {
    const group = groups.get(block.kind);
    if (!group || !matchesSource(block, filter.source)) continue;
    if (terms.length === 0) {
      group.push({ block, contentOnly: false });
      continue;
    }
    const meta = metaText(block);
    const body = block.content.toLowerCase();
    if (!terms.every((t) => meta.includes(t) || body.includes(t))) continue;
    group.push({ block, contentOnly: !terms.every((t) => meta.includes(t)) });
  }
  for (const [kind, group] of groups) {
    group.sort((a, b) => Number(a.contentOnly) - Number(b.contentOnly) || a.block.id.localeCompare(b.block.id));
    if (group.length === 0) groups.delete(kind);
  }
  return groups;
}

export function countByKind(blocks: BuildingBlock[]): Record<BlockKind, number> {
  const counts = Object.fromEntries(KIND_ORDER.map((k) => [k, 0])) as Record<BlockKind, number>;
  for (const b of blocks) counts[b.kind] += 1;
  return counts;
}

/**
 * The file path a reference names. File-backed blocks name the file the agent
 * edits; generated bodies (tool READMEs, composite workflows, inline prompts)
 * say so, since their line numbers don't index into any single file.
 */
export function referencePath(block: BuildingBlock): string {
  if (block.content_is_file) return block.path;
  if (block.path.startsWith(`${block.kind}:`)) return block.path;
  return `${block.kind}:${block.id} (generated; defined in ${block.path})`;
}

export function blockSelection(block: BuildingBlock, start?: number, end?: number): CodeSelection {
  const lines = block.content.replace(/\n$/, "").split("\n");
  const startLine = Math.max(1, start ?? 1);
  const endLine = Math.min(lines.length, end ?? lines.length);
  return {
    filePath: referencePath(block),
    startLine,
    endLine,
    content: lines.slice(startLine - 1, endLine).join("\n"),
    language: block.language,
  };
}
