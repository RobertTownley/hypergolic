export type BlockKind = "prompt" | "role" | "skill" | "tool" | "watcher" | "workflow" | "project" | "sandbox";

export interface BlockRef {
  kind: BlockKind;
  id: string;
}

export interface BlockRelation {
  label: string;
  ref: BlockRef;
}

export interface BuildingBlock {
  kind: BlockKind;
  id: string;
  name: string;
  description: string;
  tags: string[];
  origin: string;
  builtin: boolean;
  content: string;
  language: string;
  /** Where the agent reads this from in its sandbox (or a generated label). */
  path: string;
  content_is_file: boolean;
  /** Path relative to ~/.hypergolic when the source lives in the harness. */
  harness_path: string | null;
  details: Record<string, string>;
  relations: BlockRelation[];
}
