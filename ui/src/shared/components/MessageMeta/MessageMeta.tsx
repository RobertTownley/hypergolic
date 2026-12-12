import { formatTokens } from "@/shared/formatTokens";
import { contextOf, type UsageInfo } from "@/types/api";
import styles from "./MessageMeta.module.css";

interface MessageMetaProps {
  /** Sequence number (e.g. 5) or a range tuple [start, end] for grouped tool messages */
  sequence?: number | [number, number];
  /** Token usage; rendered only for assistant messages (caller decides) */
  usage?: UsageInfo | null;
  /** Context growth this turn caused (its tool results, measured at the next
   * call); when present the label breaks context into in/out. */
  inputDelta?: number | null;
  /** Pre-formatted timestamp string; rendered on the right */
  timestamp?: string | null;
}

function formatSequence(sequence: number | [number, number]): string {
  if (Array.isArray(sequence)) {
    const [start, end] = sequence;
    if (start === end) return `#${start}`;
    return `#${start}\u2013${end}`;
  }
  return `#${sequence}`;
}

function formatUsage(usage: UsageInfo, inputDelta?: number | null): { text: string; title: string } | null {
  const context = contextOf(usage);
  if (context <= 0 && usage.output_tokens <= 0) return null;

  const cacheWrite = usage.cache_creation_input_tokens ?? 0;
  const cacheRead = usage.cache_read_input_tokens ?? 0;

  const parts: string[] = [];
  if (usage.output_tokens > 0) parts.push(`${formatTokens(usage.output_tokens)} out`);
  if (usage.input_tokens > 0) parts.push(`${formatTokens(usage.input_tokens)} in`);
  if (cacheWrite > 0) parts.push(`${formatTokens(cacheWrite)} cache w`);
  if (cacheRead > 0) parts.push(`${formatTokens(cacheRead)} cache r`);
  if (inputDelta != null && inputDelta > 0) parts.push(`+${formatTokens(inputDelta)} ctx`);

  const detail = [
    `Context: ${context.toLocaleString()} tok`,
    `Output: ${usage.output_tokens.toLocaleString()}`,
    `Uncached in: ${usage.input_tokens.toLocaleString()}`,
    ...(cacheWrite > 0 ? [`Cache write: ${cacheWrite.toLocaleString()}`] : []),
    ...(cacheRead > 0 ? [`Cache read: ${cacheRead.toLocaleString()}`] : []),
    ...(inputDelta != null ? [`Next-turn delta: +${inputDelta.toLocaleString()}`] : []),
  ].join(" · ");

  return { text: parts.join(" · "), title: detail };
}

export function MessageMeta({ sequence, usage, inputDelta, timestamp }: MessageMetaProps) {
  const usageInfo = usage ? formatUsage(usage, inputDelta) : null;
  const hasLeft = sequence !== undefined || usageInfo !== null;
  const hasRight = timestamp != null && timestamp !== "";

  if (!hasLeft && !hasRight) return null;

  return (
    <div className={styles.bar}>
      {hasLeft && (
        <span className={styles.left} data-testid="message-meta-left">
          {sequence !== undefined && <span className={styles.seq}>{formatSequence(sequence)}</span>}
          {usageInfo !== null && (
            <span className={styles.usage} title={usageInfo.title}>
              {usageInfo.text}
            </span>
          )}
        </span>
      )}
      {hasRight && (
        <span className={styles.right} data-testid="message-meta-right">
          {timestamp}
        </span>
      )}
    </div>
  );
}
