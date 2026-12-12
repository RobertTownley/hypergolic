import { describe, expect, it } from "vitest";
import { parseDiff } from "./diff";
import { highlightDiff } from "./diffHighlight";
import { languageForPath } from "./language";

const text = (tokens: { text: string }[] | undefined) => tokens?.map((t) => t.text).join("");

describe("highlightDiff", () => {
  it("keeps multi-line strings coloured on each side", () => {
    const rows = parseDiff(
      ['@@ -1,3 +1,3 @@', ' x = """', '-old body', '+new body', ' """'].join("\n"),
    );
    const tokens = highlightDiff(rows, "a.py");
    const del = rows.find((r) => r.type === "del")!;
    const add = rows.find((r) => r.type === "add")!;
    expect(text(tokens.get(del))).toBe("old body");
    expect(text(tokens.get(add))).toBe("new body");
    expect(tokens.get(del)![0].style?.color).toBe(tokens.get(add)![0].style?.color);
    expect(tokens.get(add)![0].style?.color).toBeDefined();
  });

  it("switches language at file headers and skips unknown types", () => {
    const rows = parseDiff(
      [
        "diff --git a/n.txt b/n.txt",
        "@@ -0,0 +1 @@",
        "+plain",
        "diff --git a/m.ts b/m.ts",
        "@@ -0,0 +1 @@",
        "+const a = 1;",
      ].join("\n"),
      { fileHeaders: true },
    );
    const tokens = highlightDiff(rows, "");
    const [plain, code] = rows.filter((r) => r.type === "add");
    expect(tokens.has(plain)).toBe(false);
    expect(tokens.get(code)!.some((t) => t.text === "const" && t.style?.color)).toBe(true);
  });
});

describe("languageForPath", () => {
  it.each([
    ["src/a.tsx", "tsx"],
    ["Dockerfile", "docker"],
    ["dir/Makefile", "makefile"],
    [".env", "text"],
    ["README", "text"],
  ])("%s → %s", (path, lang) => expect(languageForPath(path)).toBe(lang));
});
