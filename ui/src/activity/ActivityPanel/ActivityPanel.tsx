import { useCallback, useMemo, useState } from "react";
import { useAppSelector } from "@/store";
import { selectTruncationThreshold } from "@/store/uiSlice";
import { SCROLL_TO_MESSAGE_EVENT } from "../constants";
import { formatTokens } from "@/shared/formatTokens";
import { ActivityModal } from "../ActivityModal";
import { TokenCostModal } from "@/modals/TokenCostModal";
import { useChildSessionCosts, useTokenTotals } from "@/sessions/SessionInfoBar/useSessionInfoBar";
import { useActivityPanel } from "./useActivityPanel";
import { ContextChart } from "./ActivityRow";
import { cx } from "@/utils/cx";
import styles from "./ActivityPanel.module.css";

function formatDollars(n: number): string {
  if (n < 0.01 && n > 0) return "<$0.01";
  return `$${n.toFixed(2)}`;
}

export function ActivityPanel() {
  const [activityModalOpen, setActivityModalOpen] = useState(false);
  const [costModalOpen, setCostModalOpen] = useState(false);
  const threshold = useAppSelector(selectTruncationThreshold);
  const { stats, totalMessages, latestInputTokens, contextSeries } = useActivityPanel();
  const totals = useTokenTotals();
  const { childCosts, totalChildCost } = useChildSessionCosts();

  const handleClickPoint = useCallback((messageId: string) => {
    window.dispatchEvent(new CustomEvent(SCROLL_TO_MESSAGE_EVENT, { detail: { messageId } }));
  }, []);

  const { pct, peakPct, compactedTurn } = useMemo(() => {
    const ratio = threshold > 0 ? Math.min(100, (latestInputTokens / threshold) * 100) : 0;
    let peak = latestInputTokens;
    let dropTurn: number | null = null;
    for (let i = 0; i < contextSeries.length; i++) {
      const curr = contextSeries[i].totalContext;
      if (curr > peak) peak = curr;
      if (i > 0 && curr < contextSeries[i - 1].totalContext * 0.65) {
        dropTurn = contextSeries[i].index;
      }
    }
    const peakRatio = threshold > 0 ? Math.min(100, (peak / threshold) * 100) : 0;
    return {
      pct: ratio,
      peakPct: peak > latestInputTokens * 1.25 ? peakRatio : null,
      compactedTurn: dropTurn,
    };
  }, [latestInputTokens, threshold, contextSeries]);

  const fillTone = pct >= 90 ? styles.fillDanger : pct >= 75 ? styles.fillWarn : styles.fillOk;

  return (
    <div className={styles.dock}>
      <div className={styles.metricsGrid}>
        <button
          type="button"
          className={styles.metricCard}
          onClick={() => setActivityModalOpen(true)}
        >
          <div className={styles.metricHead}>
            <span className={styles.metricLabel}>Context</span>
            <span className={styles.metricPct}>
              {latestInputTokens > 0 ? `${pct < 1 ? pct.toFixed(1) : Math.round(pct)}%` : "\u2014"}
            </span>
          </div>
          <div className={styles.metricValue}>
            {latestInputTokens > 0 ? formatTokens(latestInputTokens) : "\u2014"}
            <span className={styles.metricCeiling}> / {formatTokens(threshold)}</span>
          </div>
          <div className={styles.progressTrack}>
            <div className={cx(styles.progressFill, fillTone)} style={{ width: `${pct}%` }} />
            {peakPct !== null && (
              <span
                className={styles.peakMarker}
                style={{ left: `${peakPct}%` }}
                title="Peak before compaction"
              />
            )}
          </div>
        </button>

        <button
          type="button"
          className={styles.metricCard}
          onClick={() => setCostModalOpen(true)}
        >
          <div className={styles.metricHead}>
            <span className={styles.metricLabel}>Session cost</span>
          </div>
          <div className={styles.metricValue}>
            {formatDollars(totals.totalCost)}
          </div>
          <div className={styles.metricSub}>
            {totalChildCost > 0
              ? `+${formatDollars(totalChildCost)} children`
              : `${totalMessages} msgs · ${stats.toolCalls} tools`}
          </div>
        </button>
      </div>

      <div className={styles.chartSection}>
        <div className={styles.chartHead}>
          {contextSeries.length >= 2 && (
            <span className={styles.chartLabel}>Context history</span>
          )}
          {contextSeries.length >= 2 && compactedTurn !== null && (
            <span className={styles.compactedNote}>● #{compactedTurn}</span>
          )}
          <button
            type="button"
            className={styles.detailsLink}
            onClick={() => setActivityModalOpen(true)}
          >
            View details
          </button>
        </div>
        <ContextChart
          data={contextSeries}
          onClickPoint={handleClickPoint}
        />
      </div>

      {activityModalOpen && (
        <ActivityModal
          stats={stats}
          contextSeries={contextSeries}
          onClose={() => setActivityModalOpen(false)}
        />
      )}
      {costModalOpen && (
        <TokenCostModal
          totals={totals}
          childCosts={childCosts}
          onClose={() => setCostModalOpen(false)}
        />
      )}
    </div>
  );
}
