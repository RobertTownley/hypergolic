import { useCallback, useEffect, useRef, useState } from "react";
import { useAppSelector } from "@/store";
import { selectDiffLoading, selectSelectedDiff } from "@/store/selectors";
import { selectAnalyticsExpanded, selectGitView } from "@/store/uiSlice";
import {
  clampLeftWidth,
  defaultWidthForBucket,
  loadStoredWidths,
  maxLeftWidth,
  MIN_LEFT_WIDTH,
  resolveWidthBucket,
  saveStoredWidths,
  type WidthBucket,
} from "./workspaceSizing";

export function useWorkspaceWidth(compact: boolean) {
  const leftTab = useAppSelector((s) => s.ui.leftTab);
  const gitView = useAppSelector(selectGitView);
  const rightPanelCollapsed = useAppSelector((s) => s.ui.rightPanelCollapsed);
  const analyticsExpanded = useAppSelector(selectAnalyticsExpanded);
  const selectedDiff = useAppSelector(selectSelectedDiff);
  const diffLoading = useAppSelector(selectDiffLoading);

  const [viewportWidth, setViewportWidth] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth : 1600,
  );
  const [customWidths, setCustomWidths] = useState<Partial<Record<WidthBucket, number>>>(() =>
    loadStoredWidths(),
  );
  const hydratedRef = useRef(false);

  useEffect(() => {
    if (!hydratedRef.current) {
      hydratedRef.current = true;
      return;
    }
    const timer = window.setTimeout(() => saveStoredWidths(customWidths), 150);
    return () => window.clearTimeout(timer);
  }, [customWidths]);

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const hasSelectedDiff = selectedDiff !== null || diffLoading;
  const bucket = resolveWidthBucket(leftTab, gitView, hasSelectedDiff);
  const fullWidth = compact || (leftTab === "analytics" && analyticsExpanded);

  const rawWidth = bucket ? (customWidths[bucket] ?? defaultWidthForBucket(bucket)) : null;
  const width =
    !fullWidth && rawWidth !== null
      ? clampLeftWidth(rawWidth, viewportWidth, rightPanelCollapsed)
      : null;

  const setWidth = useCallback(
    (next: number) => {
      if (!bucket) return;
      const clamped = clampLeftWidth(next, viewportWidth, rightPanelCollapsed);
      setCustomWidths((prev) => ({ ...prev, [bucket]: clamped }));
    },
    [bucket, viewportWidth, rightPanelCollapsed],
  );

  const resetWidth = useCallback(() => {
    if (!bucket) return;
    setCustomWidths((prev) => {
      const updated = { ...prev };
      delete updated[bucket];
      return updated;
    });
  }, [bucket]);

  return {
    width,
    fullWidth,
    minWidth: MIN_LEFT_WIDTH,
    maxWidth: maxLeftWidth(viewportWidth, rightPanelCollapsed),
    setWidth,
    resetWidth,
  };
}
