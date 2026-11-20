import { useCallback } from "react";
import { useAppDispatch } from "@/store";
import { setHarnessView } from "@/store/catalogSlice";
import { useHarness } from "@/harness/useHarness";

/** Open a harness-relative path in the Harness Source Code tab, expanding its folders. */
export function useOpenSource() {
  const dispatch = useAppDispatch();
  const { selectPath, expandedPaths, setExpandedPaths } = useHarness();
  return useCallback(
    (harnessPath: string) => {
      const parts = harnessPath.split("/");
      const ancestors = parts.slice(1).map((_, i) => parts.slice(0, i + 1).join("/"));
      setExpandedPaths([...new Set([...expandedPaths, ...ancestors])]);
      selectPath(harnessPath);
      dispatch(setHarnessView("source"));
    },
    [dispatch, selectPath, expandedPaths, setExpandedPaths],
  );
}
