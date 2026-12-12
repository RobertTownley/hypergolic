import { useAppSelector } from "@/store";
import { selectIsSessionStreaming, selectStreamingBlocksForSession } from "@/store/selectors";
import { LiveTurn, Elapsed } from "@/chat/Ledger";
import { Spinner } from "@/shared/components/Spinner";
import { StreamingIndicator } from "./StreamingIndicator";
import styles from "./ChatView.module.css";

interface StreamingSectionProps {
  sessionId: string;
  isTruncating: boolean;
  isRetrying: boolean;
}

// Owns the only subscription to streaming blocks. Streaming deltas update
// this array on every token, so any component that selects it re-renders
// per token — keeping the subscription here means a delta re-renders this
// leaf, not ChatView and the finished transcript above it.
export function StreamingSection({ sessionId, isTruncating, isRetrying }: StreamingSectionProps) {
  const streaming = useAppSelector((s) => selectIsSessionStreaming(s, sessionId));
  const blocks = useAppSelector((s) => selectStreamingBlocksForSession(s, sessionId));

  if (!streaming) return null;
  const mode = isRetrying ? "retrying" : isTruncating ? "truncating" : "thinking";
  const defined = blocks.filter(Boolean);
  if (defined.length === 0) return <StreamingIndicator mode={mode} />;
  const allStopped = defined.every((b) => b.stoppedAt !== undefined);
  const lastStoppedAt = allStopped
    ? defined.reduce((max, b) => Math.max(max, b.stoppedAt ?? 0), 0)
    : undefined;
  return (
    <>
      <LiveTurn blocks={blocks} />
      {isRetrying ? (
        <StreamingIndicator mode="retrying" />
      ) : (
        <>
          {allStopped && (
            <div className={styles.generatingRow} data-testid="generating-indicator">
              <Spinner size="small" />
              <span>Generating…</span>
              {lastStoppedAt !== undefined && lastStoppedAt > 0 && <Elapsed since={lastStoppedAt} />}
            </div>
          )}
          <div className={styles.activeBar} />
        </>
      )}
    </>
  );
}
