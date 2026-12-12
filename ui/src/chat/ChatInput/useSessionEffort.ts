import { useCallback, useMemo } from "react";
import type { Effort } from "@/types/api";
import { useAppDispatch, useAppSelector } from "@/store";
import { setSessionError } from "@/store/messagesSlice";
import { setSessionEffort } from "@/store/sessionsSlice";
import { selectModels, setDraftText } from "@/store/uiSlice";

export function useSessionEffort(sessionId: string) {
  const dispatch = useAppDispatch();
  const sessionModel = useAppSelector((s) => s.sessions.entities[sessionId]?.model);
  const models = useAppSelector(selectModels);

  const modelInfo = useMemo(
    () => (sessionModel ? models.find((m) => m.key === sessionModel) : undefined),
    [models, sessionModel],
  );
  const supportedEfforts = useMemo(
    () => modelInfo?.supported_efforts ?? [],
    [modelInfo],
  );
  const defaultEffort = modelInfo?.default_effort ?? null;

  const handleEffortChange = useCallback(
    (effort: Effort | null) => {
      dispatch(setSessionEffort({ sessionId, effort }))
        .unwrap()
        .catch((err: unknown) => {
          dispatch(
            setSessionError({
              sessionId,
              error: err instanceof Error ? err.message : "Failed to update effort",
            }),
          );
        });
    },
    [dispatch, sessionId],
  );

  const runEffortCommand = useCallback(
    (args: string) => {
      if (supportedEfforts.length === 0) {
        dispatch(setSessionError({ sessionId, error: "This model does not support reasoning effort" }));
        return;
      }
      const arg = args.trim().toLowerCase();
      if (arg === "default" || arg === "reset" || arg === "auto") {
        handleEffortChange(null);
        dispatch(setDraftText({ sessionId, text: "" }));
        return;
      }
      const match = supportedEfforts.find((lvl) => lvl === arg);
      if (!match) {
        dispatch(
          setSessionError({
            sessionId,
            error: `Unknown effort "${args}". Available: default, ${supportedEfforts.join(", ")}`,
          }),
        );
        return;
      }
      handleEffortChange(match);
      dispatch(setDraftText({ sessionId, text: "" }));
    },
    [supportedEfforts, sessionId, dispatch, handleEffortChange],
  );

  return { supportedEfforts, defaultEffort, handleEffortChange, runEffortCommand };
}
