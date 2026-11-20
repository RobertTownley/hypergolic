import { createSelector } from "@reduxjs/toolkit";
import { selectIsSessionStreaming, selectMessagesForSession } from "@/store/selectors";
import { selectLedgerMode } from "@/store/uiSlice";
import { buildLedger } from "./ledgerModel";
import { foldQuietRuns } from "./quietRuns";
import { nestCompactedRuns } from "./turnSummaries";

// Streaming toggles at turn boundaries only, so the view stays stable across deltas.
export const selectLedgerItems = createSelector(
  [selectMessagesForSession, selectIsSessionStreaming, selectLedgerMode],
  (m, live, mode) => {
    const items = nestCompactedRuns(buildLedger(m));
    return mode === "trace" ? items : foldQuietRuns(items, live);
  },
);
