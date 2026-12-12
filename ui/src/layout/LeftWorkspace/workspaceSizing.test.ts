import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import {
  clampLeftWidth,
  defaultWidthForBucket,
  LEFT_WIDTH_STORAGE_KEY,
  loadStoredWidths,
  resolveWidthBucket,
  saveStoredWidths,
} from "./workspaceSizing";

function createMemoryStorage() {
  const map = new Map<string, string>();
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => {
      map.set(key, value);
    },
    removeItem: (key: string) => {
      map.delete(key);
    },
  };
}

describe("workspaceSizing", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", createMemoryStorage());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("resolves distinct buckets for clean git history vs git diff", () => {
    expect(resolveWidthBucket("git", "history", false)).toBe("git");
    expect(resolveWidthBucket("git", "diff", false)).toBe("git-diff");
    expect(resolveWidthBucket("git", "history", true)).toBe("git-diff");
    expect(resolveWidthBucket("projects", "history", false)).toBe("projects");
    expect(resolveWidthBucket("chat", "history", false)).toBeNull();
  });

  it("assigns wider defaults to split and dashboard tabs than compact tabs", () => {
    expect(defaultWidthForBucket("projects")).toBeLessThan(defaultWidthForBucket("files"));
    expect(defaultWidthForBucket("git")).toBeLessThan(defaultWidthForBucket("git-diff"));
    expect(defaultWidthForBucket("help")).toBeLessThan(defaultWidthForBucket("analytics"));
  });

  it("clamps width to preserve minimum chat width", () => {
    expect(clampLeftWidth(1200, 1440, false)).toBe(684);
    expect(clampLeftWidth(120, 1920, false)).toBe(340);
    expect(clampLeftWidth(920, 1920, false)).toBe(920);
  });

  it("persists and loads valid stored widths", () => {
    saveStoredWidths({ git: 540, files: 880 });
    expect(globalThis.localStorage.getItem(LEFT_WIDTH_STORAGE_KEY)).toBeTruthy();
    expect(loadStoredWidths()).toEqual({ git: 540, files: 880 });
  });
});
