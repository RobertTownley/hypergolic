import { describe, it, expect } from "vitest";
import { markdownSections } from "./sections";

describe("markdownSections", () => {
  it("spans each heading to the next at its level or above", () => {
    const md = "# Top\nintro\n## A\na\n## B\nb\n# Next\nz\n";
    expect(markdownSections(md)).toEqual([
      { title: "Top", level: 1, startLine: 1, endLine: 6 },
      { title: "A", level: 2, startLine: 3, endLine: 4 },
      { title: "B", level: 2, startLine: 5, endLine: 6 },
      { title: "Next", level: 1, startLine: 7, endLine: 8 },
    ]);
  });

  it("ignores headings inside code fences", () => {
    const md = "## Real\n```bash\n# comment\n```\n";
    expect(markdownSections(md).map((s) => s.title)).toEqual(["Real"]);
  });
});
