import { describe, it, expect } from "vitest";
import { filterCommitRefs, parseCommitMessage } from "./parseCommitMessage";

describe("parseCommitMessage", () => {
  it("extracts size tag, diffstat, and ticket id cleanly", () => {
    expect(
      parseCommitMessage("[Small] [+181/-70] ACME-1588: Publish fingerprinted images (#2024)"),
    ).toEqual({
      subject: "Publish fingerprinted images (#2024)",
      ticket: "ACME-1588",
      additions: 181,
      deletions: 70,
    });
  });

  it("extracts ticket id without colon or diffstat", () => {
    expect(parseCommitMessage("ACME-1454 - Add order history page")).toEqual({
      subject: "Add order history page",
      ticket: "ACME-1454",
      additions: null,
      deletions: null,
    });
  });

  it("does not misclassify technical standards like UTF-8 or HTTP-2 as tickets", () => {
    expect(parseCommitMessage("UTF-8 handling in parser")).toEqual({
      subject: "UTF-8 handling in parser",
      ticket: null,
      additions: null,
      deletions: null,
    });
    expect(parseCommitMessage("HTTP-2 connection pooling")).toEqual({
      subject: "HTTP-2 connection pooling",
      ticket: null,
      additions: null,
      deletions: null,
    });
    expect(parseCommitMessage("SHA-256: verify webhook signatures")).toEqual({
      subject: "SHA-256: verify webhook signatures",
      ticket: null,
      additions: null,
      deletions: null,
    });
  });

  it("leaves plain commit messages untouched", () => {
    expect(parseCommitMessage("remove unused code (#2023)")).toEqual({
      subject: "remove unused code (#2023)",
      ticket: null,
      additions: null,
      deletions: null,
    });
  });
});

describe("filterCommitRefs", () => {
  it("omits origin/HEAD when another origin branch ref is present", () => {
    expect(filterCommitRefs("HEAD -> main, origin/main, origin/HEAD")).toEqual([
      "HEAD -> main",
      "origin/main",
    ]);
  });

  it("keeps origin/HEAD if it is the only origin ref", () => {
    expect(filterCommitRefs("origin/HEAD")).toEqual(["origin/HEAD"]);
  });
});
