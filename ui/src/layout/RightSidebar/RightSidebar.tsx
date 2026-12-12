import { useEffect } from "react";
import { useAppDispatch, useAppSelector } from "@/store";
import { loadSessionContext } from "@/store/sessionsSlice";
import { ActivityPanel } from "@/activity/ActivityPanel";
import { SessionList } from "@/sessions/SessionList";
import { SessionConfigDock } from "@/sessions/SessionInfoBar";
import styles from "./RightSidebar.module.css";

export function RightSidebar() {
  const dispatch = useAppDispatch();
  const activeSessionId = useAppSelector((s) => s.sessions.activeSessionId);

  useEffect(() => {
    if (activeSessionId) {
      dispatch(loadSessionContext(activeSessionId));
    }
  }, [activeSessionId, dispatch]);

  return (
    <div className={styles.sidebar}>
      <SessionList />
      <ActivityPanel />
      <SessionConfigDock />
    </div>
  );
}
