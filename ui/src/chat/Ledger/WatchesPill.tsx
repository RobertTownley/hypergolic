import { useEffect, useRef, useState } from "react";
import { RadarIcon, XIcon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { loadSessionWatches, selectSessionWatches } from "@/store/watchesSlice";
import { cancelSessionWatch } from "@/api/sessions";
import { Tooltip } from "@/shared/components/Tooltip";
import { cx } from "@/utils/cx";
import styles from "./WatchesPill.module.css";

export function WatchesPill({ sessionId }: { sessionId: string }) {
  const dispatch = useAppDispatch();
  const watches = useAppSelector((s) => selectSessionWatches(s, sessionId));
  const fallbackCount = useAppSelector(
    (s) => s.sessions.entities[sessionId]?.active_watch_count ?? 0,
  );
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const count = watches.length > 0 ? watches.length : fallbackCount;

  useEffect(() => {
    if (!open) return;
    if (watches.length === 0 && fallbackCount > 0) {
      void dispatch(loadSessionWatches(sessionId));
    }
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open, watches.length, fallbackCount, dispatch, sessionId]);

  if (count === 0) return null;

  const hasError = watches.some((w) => !!w.last_error);
  const single = watches.length === 1 ? watches[0] : null;

  const handleStop = async (watchId: string) => {
    await cancelSessionWatch(sessionId, watchId);
    void dispatch(loadSessionWatches(sessionId));
  };

  return (
    <div className={styles.wrap} ref={wrapRef}>
      <button
        type="button"
        className={cx(styles.pill, hasError && styles.pillWarn)}
        onClick={() => setOpen((v) => !v)}
        data-testid="watches-pill"
      >
        <RadarIcon />
        {single ? (
          <>
            <span>Watching</span>
            <span className={styles.keyMono}>{single.watch_key}</span>
          </>
        ) : (
          <span>{count} {count === 1 ? "watch" : "watches"}</span>
        )}
      </button>

      {open && (
        <div className={styles.popover} role="dialog" aria-label="Active watches">
          <div className={styles.popHead}>Active watches</div>
          {watches.map((w) => (
            <div key={w.id} className={styles.item}>
              <div className={styles.itemInfo}>
                <span className={styles.itemName}>{w.watcher_name}</span>
                <span className={styles.itemKey}>{w.watch_key}</span>
                {w.last_error && <span className={styles.itemErr}>{w.last_error}</span>}
              </div>
              <Tooltip title="Stop watching">
                <button
                  type="button"
                  className={styles.stopBtn}
                  aria-label={`Stop watching ${w.watch_key}`}
                  onClick={() => void handleStop(w.id)}
                >
                  <XIcon />
                </button>
              </Tooltip>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
