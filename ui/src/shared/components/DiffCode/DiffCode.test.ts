import { describe, expect, it } from "vitest";
import { split } from "./DiffCode";

describe("split", () => {
  it("cuts syntax tokens at changed-word boundaries", () => {
    const style = { color: "red" };
    const pieces = split([{ text: "foo" }, { text: "(bar)", style }], [[2, 5], [7, 8]]);
    expect(pieces.map((p) => [p.text, p.changed, p.style])).toEqual([
      ["fo", false, undefined],
      ["o", true, undefined],
      ["(b", true, style],
      ["ar", false, style],
      [")", true, style],
    ]);
  });

  it("handles a range ending exactly at a token end", () => {
    const pieces = split([{ text: "ab" }, { text: "cd" }], [[0, 2]]);
    expect(pieces.map((p) => [p.text, p.changed])).toEqual([
      ["ab", true],
      ["cd", false],
    ]);
  });
});
