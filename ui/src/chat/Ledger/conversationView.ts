import { createSelector } from "@reduxjs/toolkit";
import { selectMessagesForSession } from "@/store/selectors";
import { buildLedger } from "./ledgerModel";
import { nestCompactedRuns } from "./turnSummaries";

export const selectLedgerItems = createSelector(
  [selectMessagesForSession],
  (m) => nestCompactedRuns(buildLedger(m)),
);
