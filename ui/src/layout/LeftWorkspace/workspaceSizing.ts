import type { LeftTab, GitViewMode } from "@/store/uiSlice";

export type WidthBucket =
  | "git"
  | "git-diff"
  | "files"
  | "projects"
  | "harness"
  | "help"
  | "analytics";

export const LEFT_WIDTH_STORAGE_KEY = "hypergolic.leftWidths";
export const ICON_BAR_WIDTH = 36;
export const RIGHT_SIDEBAR_WIDTH = 280;
export const MIN_LEFT_WIDTH = 340;
export const MIN_CHAT_WIDTH = 440;

const DEFAULT_WIDTHS: Record<WidthBucket, number> = {
  projects: 460,
  git: 500,
  "git-diff": 760,
  help: 740,
  files: 820,
  harness: 840,
  analytics: 920,
};

export function resolveWidthBucket(
  leftTab: LeftTab,
  gitView: GitViewMode,
  hasSelectedDiff: boolean,
): WidthBucket | null {
  if (leftTab === "chat" || leftTab === "sessions") return null;
  if (leftTab === "git") {
    return hasSelectedDiff || gitView === "diff" ? "git-diff" : "git";
  }
  return leftTab;
}

export function defaultWidthForBucket(bucket: WidthBucket): number {
  return DEFAULT_WIDTHS[bucket];
}

export function maxLeftWidth(viewportWidth: number, rightPanelCollapsed: boolean): number {
  const chrome = ICON_BAR_WIDTH + (rightPanelCollapsed ? 0 : RIGHT_SIDEBAR_WIDTH);
  return Math.max(MIN_LEFT_WIDTH, viewportWidth - chrome - MIN_CHAT_WIDTH);
}

export function clampLeftWidth(
  desired: number,
  viewportWidth: number,
  rightPanelCollapsed: boolean,
): number {
  const upper = maxLeftWidth(viewportWidth, rightPanelCollapsed);
  return Math.round(Math.min(Math.max(desired, MIN_LEFT_WIDTH), upper));
}

export function loadStoredWidths(): Partial<Record<WidthBucket, number>> {
  try {
    const raw = globalThis.localStorage?.getItem(LEFT_WIDTH_STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return {};
    const result: Partial<Record<WidthBucket, number>> = {};
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (key in DEFAULT_WIDTHS && typeof value === "number" && Number.isFinite(value)) {
        result[key as WidthBucket] = value;
      }
    }
    return result;
  } catch {
    return {};
  }
}

export function saveStoredWidths(widths: Partial<Record<WidthBucket, number>>): void {
  try {
    globalThis.localStorage?.setItem(LEFT_WIDTH_STORAGE_KEY, JSON.stringify(widths));
  } catch {
    return;
  }
}
