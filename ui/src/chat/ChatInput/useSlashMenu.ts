import { useState, useMemo, useCallback } from "react";
import type { Effort, WorkflowInfo } from "@/types/api";
import { formatEffortLabel } from "@/shared/components";
import { useOnChange } from "@/hooks/useOnChange";
import { useAppDispatch } from "@/store";
import { setDraftText, setDraftWorkflow } from "@/store/uiSlice";
import {
  effortMenuQuery,
  matchSlashCommands,
  slashMenuQuery,
  workflowMenuQuery,
  type SlashCommand,
} from "./slashCommands";

export interface SlashMenuItem extends SlashCommand {
  workflowId?: string;
  effortChoice?: { value: Effort | null };
}

function menuItems(
  text: string,
  workflows: WorkflowInfo[],
  supportedEfforts: readonly Effort[],
  defaultEffort: Effort | null,
): SlashMenuItem[] {
  const wfQuery = workflowMenuQuery(text);
  if (wfQuery !== null) {
    return workflows
      .filter((w) => w.name.toLowerCase().includes(wfQuery))
      .map((w) => ({
        name: `workflow ${w.name}`,
        description: w.description ?? "",
        workflowId: w.id,
      }));
  }
  const effQuery = effortMenuQuery(text);
  if (effQuery !== null && supportedEfforts.length > 0) {
    const defaultSuffix = defaultEffort ? ` (${formatEffortLabel(defaultEffort)})` : "";
    const options: SlashMenuItem[] = [
      {
        name: "effort default",
        description: `Use model default${defaultSuffix}`,
        effortChoice: { value: null },
      },
      ...supportedEfforts.map((lvl) => ({
        name: `effort ${lvl}`,
        description: `Set reasoning effort to ${formatEffortLabel(lvl)}`,
        effortChoice: { value: lvl },
      })),
    ];
    return options.filter((o) => o.name.slice("effort ".length).startsWith(effQuery));
  }
  const query = slashMenuQuery(text);
  if (query === null) return [];
  return matchSlashCommands(query).filter((c) => {
    if (c.name === "workflow") return workflows.length > 0;
    if (c.name === "effort") return supportedEfforts.length > 0;
    return true;
  });
}

export function useSlashMenu(
  sessionId: string,
  text: string,
  workflows: WorkflowInfo[],
  supportedEfforts: readonly Effort[] = [],
  defaultEffort: Effort | null = null,
  onSelectEffort?: (effort: Effort | null) => void,
) {
  const dispatch = useAppDispatch();
  const [index, setIndex] = useState(0);
  const [dismissed, setDismissed] = useState(false);

  const items = useMemo(
    () => menuItems(text, workflows, supportedEfforts, defaultEffort),
    [text, workflows, supportedEfforts, defaultEffort],
  );
  const open = items.length > 0 && !dismissed;
  const selectedIndex = Math.min(index, Math.max(items.length - 1, 0));

  useOnChange(text, () => {
    setIndex(0);
    setDismissed(false);
  });

  const select = useCallback((item: SlashMenuItem) => {
    if (item.workflowId) {
      dispatch(setDraftWorkflow({ sessionId, workflowId: item.workflowId }));
      dispatch(setDraftText({ sessionId, text: "" }));
    } else if (item.effortChoice) {
      onSelectEffort?.(item.effortChoice.value);
      dispatch(setDraftText({ sessionId, text: "" }));
    } else {
      dispatch(setDraftText({ sessionId, text: `/${item.name} ` }));
    }
  }, [dispatch, sessionId, onSelectEffort]);

  const handleMenuKey = useCallback((e: React.KeyboardEvent): boolean => {
    if (!open) return false;
    if (e.key === "ArrowDown") {
      setIndex((i) => (i + 1) % items.length);
    } else if (e.key === "ArrowUp") {
      setIndex((i) => (i - 1 + items.length) % items.length);
    } else if (e.key === "Tab" || e.key === "Enter") {
      select(items[selectedIndex]);
    } else if (e.key === "Escape") {
      setDismissed(true);
    } else {
      return false;
    }
    e.preventDefault();
    return true;
  }, [open, items, selectedIndex, select]);

  return { open, items, selectedIndex, setIndex, select, handleMenuKey };
}
