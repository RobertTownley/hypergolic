import { useEffect } from "react";
import { useWebSocket } from "@/api/WebSocketProvider";

const reported = new Set<string>();

/**
 * Tell the server an approval card is on screen: mounted *and* the tab is
 * visible. Feeds the `approval.displayed` audit event, so a missed card is
 * provable as missed rather than guessed at. Once per card per surface per page.
 */
export function useApprovalDisplayed(
  sessionId: string,
  toolUseId: string | null | undefined,
  surface: "card" | "merge_review",
): void {
  const { sendRaw } = useWebSocket();
  useEffect(() => {
    if (!toolUseId) return;
    const key = `${toolUseId}:${surface}`;
    const report = () => {
      if (reported.has(key) || document.visibilityState !== "visible") return;
      reported.add(key);
      sendRaw({
        type: "tool_approval_displayed", tool_use_id: toolUseId,
        session_id: sessionId, surface,
      }).catch(() => reported.delete(key));
    };
    report();
    document.addEventListener("visibilitychange", report);
    return () => document.removeEventListener("visibilitychange", report);
  }, [sessionId, toolUseId, surface, sendRaw]);
}
