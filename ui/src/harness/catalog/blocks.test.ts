import { describe, it, expect } from "vitest";
import type { BuildingBlock } from "@/types/api";
import { blockSelection, countByKind, filterBlocks, referencePath } from "./blocks";

function block(overrides: Partial<BuildingBlock>): BuildingBlock {
  return {
    kind: "skill",
    id: "x",
    name: "X",
    description: "",
    tags: [],
    origin: "app",
    builtin: false,
    content: "",
    language: "markdown",
    path: "/harness/x.md",
    content_is_file: true,
    harness_path: "x.md",
    details: {},
    relations: [],
    ...overrides,
  };
}

const taskwell = block({ id: "taskwell", name: "Taskwell", tags: ["ticket"], content: "Move tickets to Done" });
const git = block({ id: "git", name: "Git", builtin: true, content: "land work; tickets optional" });
const cmd = block({ kind: "tool", id: "cmd", name: "Cmd", builtin: true });

describe("filterBlocks", () => {
  it("groups every block in kind order with no filters", () => {
    const groups = filterBlocks([cmd, taskwell, git], { query: "", kinds: [], source: "all" });
    expect([...groups.keys()]).toEqual(["skill", "tool"]);
    expect(groups.get("skill")!.map((m) => m.block.id)).toEqual(["git", "taskwell"]);
  });

  it("ranks metadata matches above body-only matches", () => {
    const groups = filterBlocks([git, taskwell], { query: "ticket", kinds: [], source: "all" });
    expect(groups.get("skill")!.map((m) => [m.block.id, m.contentOnly])).toEqual([
      ["taskwell", false],
      ["git", true],
    ]);
  });

  it("requires every term to match", () => {
    const groups = filterBlocks([git, taskwell], { query: "ticket done", kinds: [], source: "all" });
    expect(groups.get("skill")!.map((m) => m.block.id)).toEqual(["taskwell"]);
  });

  it("filters by kind and source", () => {
    expect([...filterBlocks([cmd, taskwell, git], { query: "", kinds: ["tool"], source: "all" }).keys()]).toEqual(["tool"]);
    const mine = filterBlocks([cmd, taskwell, git], { query: "", kinds: [], source: "mine" });
    expect([...mine.values()].flat().map((m) => m.block.id)).toEqual(["taskwell"]);
  });
});

describe("references", () => {
  it("names the file for file-backed blocks", () => {
    expect(referencePath(taskwell)).toBe("/harness/x.md");
  });

  it("marks generated content", () => {
    const tool = block({ kind: "tool", id: "deploy", content_is_file: false, path: "/harness/tools/deploy.py" });
    expect(referencePath(tool)).toBe("tool:deploy (generated; defined in /harness/tools/deploy.py)");
    const inline = block({ id: "s", content_is_file: false, path: "skill:s (inline prompt)" });
    expect(referencePath(inline)).toBe("skill:s (inline prompt)");
  });

  it("slices the selected lines and clamps the range", () => {
    const b = block({ content: "one\ntwo\nthree\n" });
    expect(blockSelection(b, 2, 9)).toMatchObject({ startLine: 2, endLine: 3, content: "two\nthree" });
    expect(blockSelection(b)).toMatchObject({ startLine: 1, endLine: 3 });
  });

  it("counts by kind", () => {
    expect(countByKind([taskwell, git, cmd])).toMatchObject({ skill: 2, tool: 1, role: 0 });
  });
});
