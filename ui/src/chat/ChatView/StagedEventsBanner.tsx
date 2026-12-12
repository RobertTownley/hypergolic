import { useState } from "react";
import { PlayIcon, RadarIcon, XIcon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { loadSessionWatches, selectSessionStagedEvents } from "@/store/watchesSlice";
import { dismissSessionEvents, wakeSessionEvents } from "@/api/sessions";
import { Button } from "@/shared/components/Button";
import styles from "./StagedEventsBanner.module.css";

export function StagedEventsBanner({ sessionId }: { sessionId: string }) {
  const dispatch = useAppDispatch();
  const events = useAppSelector((s) => selectSessionStagedEvents(s, sessionId));
  const [busy, setBusy] = useState(false);

  if (events.length === 0) return null;

  const first = events[0];
  const headline =
    events.length === 1
      ? first.title
      : `${first.title} (+${events.length - 1} more)`;
  const sub = `${first.watcher_name} ${first.watch_key}`.trim();

  const handleWake = async () => {
    setBusy(true);
    try {
      await wakeSessionEvents(sessionId);
      void dispatch(loadSessionWatches(sessionId));
    } finally {
      setBusy(false);
    }
  };

  const handleDismiss = async () => {
    setBusy(true);
    try {
      await dismissSessionEvents(sessionId);
      void dispatch(loadSessionWatches(sessionId));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={styles.banner} data-testid="staged-events-banner">
      <div className={styles.left}>
        <span className={styles.icon}>
          <RadarIcon />
        </span>
        <div className={styles.textCol}>
          <span className={styles.headline} title={headline}>
            {headline}
          </span>
          <span className={styles.sub}>{sub}</span>
        </div>
      </div>
      <div className={styles.actions}>
        <Button
          variant="primary"
          size="small"
          icon={<PlayIcon />}
          disabled={busy}
          onClick={() => void handleWake()}
        >
          Wake agent
        </Button>
        <Button
          variant="ghost"
          size="small"
          icon={<XIcon />}
          disabled={busy}
          onClick={() => void handleDismiss()}
        >
          Dismiss
        </Button>
      </div>
    </div>
  );
}
