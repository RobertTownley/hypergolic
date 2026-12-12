import { useCallback, useEffect, useState } from "react";
import { useSessions } from "@/hooks/useSession";
import { useAppSelector } from "@/store";
import { selectJumpToSessionId } from "@/store/selectors";
import { selectWorkingHours } from "@/store/uiSlice";
import { isWithinWorkingHours } from "@/utils/workingHours";
import { NEW_SESSION_EVENT, JUMP_TO_SESSION_EVENT, FOCUS_CHAT_EVENT } from "@/hooks/useKeyboardShortcuts";
import type { Effort, Session } from "@/types/api";

export function useSessionList() {
  const hasProjects = useAppSelector((s) => s.projects.ids.length > 0);
  const {
    ids,
    entities,
    activeSessionId,
    getChildSessions,
    createSession,
    deleteSession,
    selectSession,
  } = useSessions();

  const clientMessageCount = useAppSelector(
    (s) => activeSessionId ? s.messages.bySessionId[activeSessionId]?.length ?? 0 : 0,
  );
  const serverMessageCount = activeSessionId ? entities[activeSessionId]?.message_count ?? 0 : 0;
  const activeMessageCount = Math.max(serverMessageCount, clientMessageCount);

  const [showModal, setShowModal] = useState(false);
  const [pulseSessionId, setPulseSessionId] = useState<string | null>(null);
  const [workingHoursMessage, setWorkingHoursMessage] = useState<string | null>(null);

  const workingHours = useAppSelector(selectWorkingHours);

  const triggerNewSession = useCallback(() => {
    if (!hasProjects) return;
    if (workingHours && !isWithinWorkingHours(workingHours, new Date())) {
      setWorkingHoursMessage(workingHours.message);
      return;
    }
    setShowModal(true);
  }, [hasProjects, workingHours]);

  const overrideWorkingHours = useCallback(() => {
    setWorkingHoursMessage(null);
    setShowModal(true);
  }, []);

  const cancelWorkingHours = useCallback(() => setWorkingHoursMessage(null), []);

  useEffect(() => {
    window.addEventListener(NEW_SESSION_EVENT, triggerNewSession);
    return () => window.removeEventListener(NEW_SESSION_EVENT, triggerNewSession);
  }, [triggerNewSession]);

  const jumpToSessionId = useAppSelector(selectJumpToSessionId);

  useEffect(() => {
    const jump = () => {
      if (jumpToSessionId) {
        selectSession(jumpToSessionId);
        window.dispatchEvent(new Event(FOCUS_CHAT_EVENT));
      }
    };
    window.addEventListener(JUMP_TO_SESSION_EVENT, jump);
    return () => window.removeEventListener(JUMP_TO_SESSION_EVENT, jump);
  }, [jumpToSessionId, selectSession]);

  const handleNewSession = async (
    projectId: string,
    baseBranch: string,
    model: string,
    role: string,
    effort?: Effort | null,
  ) => {
    if (activeSessionId && activeMessageCount === 0) {
      const active = entities[activeSessionId];
      if (
        active &&
        active.project_id === projectId &&
        active.model === model &&
        active.role === role &&
        (active.effort ?? null) === (effort ?? null) &&
        (active.base_branch ?? null) === baseBranch
      ) {
        setShowModal(false);
        setPulseSessionId(activeSessionId);
        setTimeout(() => setPulseSessionId(null), 600);
        return;
      }
    }
    setShowModal(false);
    await createSession(projectId, baseBranch, model, role, effort);
  };

  const handleSelectSession = (id: string) => {
    selectSession(id);
  };

  const handleDeleteSession = (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    deleteSession(id);
  };

  return {
    ids,
    entities: entities as Record<string, Session>,
    activeSessionId,
    getChildSessions,
    showModal,
    setShowModal,
    pulseSessionId,
    hasProjects,
    triggerNewSession,
    workingHoursMessage,
    overrideWorkingHours,
    cancelWorkingHours,
    handleNewSession,
    handleSelectSession,
    handleDeleteSession,
  };
}
