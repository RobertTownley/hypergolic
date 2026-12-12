import { describe, expect, it } from "vitest";
import { parseDiff } from "./diff";
import { wordChanges } from "./wordDiff";

const marked = (content: string, ranges: [number, number][] | undefined) =>
  ranges?.map(([s, e]) => content.slice(s, e));

describe("wordChanges", () => {
  it("marks only the words that changed in a paired line", () => {
    const rows = parseDiff(
      ["@@ -1 +1 @@", "-conn = connect(url, timeout=10)", "+conn = connect(url, timeout=30, retries=2)"].join("\n"),
    );
    const changes = wordChanges(rows);
    const [del, add] = rows.filter((r) => r.type !== "hunk");
    expect(marked(del.content, changes.get(del))).toEqual(["10"]);
    expect(marked(add.content, changes.get(add))).toEqual(["30, retries=2"]);
  });

  it("skips rewritten lines and unbalanced blocks", () => {
    const rewritten = parseDiff(["@@ -1 +1 @@", "-return total", "+raise ValueError(msg)"].join("\n"));
    expect(wordChanges(rewritten).size).toBe(0);
    const unbalanced = parseDiff(["@@ -1 +1,2 @@", "-a = 1", "+a = 2", "+b = 3"].join("\n"));
    expect(wordChanges(unbalanced).size).toBe(0);
  });
});
