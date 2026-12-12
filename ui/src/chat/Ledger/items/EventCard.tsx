import { memo, useState } from "react";
import { ChevronRightIcon, RadarIcon } from "lucide-react";
import { MessageMeta } from "@/shared/components";
import { MarkdownContent } from "@/chat/MarkdownContent";
import { formatTimestamp } from "@/utils/formatTimestamp";
import type { Message } from "@/types/api";
import { cx } from "@/utils/cx";
import styles from "./EventCard.module.css";

function stripEventXml(raw: string): string {
  const withoutOpen = raw.replace(/^<event\b[^>]*>\s*/, "");
  const withoutInstr = withoutOpen.replace(/<instructions>[\s\S]*?<\/instructions>\s*/, "");
  return withoutInstr.replace(/\s*<\/event>\s*$/, "").trim();
}

export const EventCard = memo(function EventCard({
  message,
  sequence,
}: {
  message: Message;
  sequence?: number;
}) {
  const [payloadOpen, setPayloadOpen] = useState(false);
  const timestamp = message.created_at ? formatTimestamp(message.created_at) : null;
  const first = message.content[0];
  const meta = first?.meta;
  const sourceLabel = meta?.watcher_name ?? meta?.watcher_id ?? "Watcher";
  const watchKey = meta?.watch_key;
  const title = meta?.title ?? "External event";
  const kind = meta?.kind;
  const body = meta?.body ?? (first?.text ? stripEventXml(first.text) : "");
  const hasData = meta?.data != null && Object.keys(meta.data).length > 0;

  return (
    <div
      data-message-id={message.id}
      data-testid="event-card"
      className={cx(styles.card, message.truncated && styles.truncated)}
    >
      <MessageMeta sequence={sequence} timestamp={timestamp} />
      <div className={styles.header}>
        <div className={styles.badgeRow}>
          <span className={styles.icon}>
            <RadarIcon />
          </span>
          <span className={styles.sourcePill}>
            <span>{sourceLabel}</span>
            {watchKey && <span className={styles.watchKey}>{watchKey}</span>}
          </span>
          {kind && <span className={styles.kindTag}>{kind}</span>}
        </div>
        <div className={styles.title}>{title}</div>
      </div>
      {body && (
        <div className={styles.body}>
          <MarkdownContent text={body} />
        </div>
      )}
      {hasData && (
        <div className={styles.payloadWrap}>
          <button
            type="button"
            className={styles.payloadToggle}
            onClick={() => setPayloadOpen((v) => !v)}
          >
            <ChevronRightIcon className={cx(styles.caret, payloadOpen && styles.caretOpen)} />
            <span>Payload</span>
          </button>
          {payloadOpen && (
            <pre className={styles.payloadPre}>{JSON.stringify(meta?.data, null, 2)}</pre>
          )}
        </div>
      )}
    </div>
  );
});
