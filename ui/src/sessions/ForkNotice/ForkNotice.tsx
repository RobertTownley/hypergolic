import { useEffect, useState } from "react";
import { useAppDispatch, useAppSelector } from "@/store";
import { setActiveSession } from "@/store/sessionsSlice";
import { dismissForkNotice, selectForkNotice, type ForkNotice as Notice } from "@/store/uiSlice";
import styles from "./ForkNotice.module.css";

export const FORK_NOTICE_MS = 5000;

const shortId = (id: string) => id.slice(0, 8);

export function ForkNotice() {
  const notice = useAppSelector(selectForkNotice);
  if (!notice) return null;
  return <ForkNoticeToast key={notice.forkedId} notice={notice} />;
}

function ForkNoticeToast({ notice }: { notice: Notice }) {
  const dispatch = useAppDispatch();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const paused = hovered || focused;

  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(() => dispatch(dismissForkNotice()), FORK_NOTICE_MS);
    return () => clearTimeout(timer);
  }, [paused, dispatch]);

  return (
    <button
      type="button"
      className={styles.notice}
      onClick={() => dispatch(setActiveSession(notice.forkedId))}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
    >
      <span className={styles.title}>Session {shortId(notice.sourceId)} Forked</span>
      <span className={styles.detail}>New Session ID: {shortId(notice.forkedId)}</span>
      <span className={styles.hint}>Click to open</span>
    </button>
  );
}
