import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { Pricing } from "@/api/system";
import { useOnChange } from "@/hooks/useOnChange";
import { useAppDispatch, useAppSelector } from "@/store";
import { selectActiveProjectId } from "@/store/selectors";
import { selectDefaultModel, selectModels } from "@/store/uiSlice";
import {
  loadProjectBranches,
  loadProjectRoles,
  selectProjectBranches,
  selectProjectRoles,
} from "@/store/projectsSlice";

const MODEL_SHORTCUTS = "123456789";
const PROJECT_SHORTCUTS = "qwert";
const ROLE_SHORTCUTS = "asdfg";

export interface ModelOption {
  value: string;
  label: string;
  provider: string;
  price: string;
  shortcut: string | null;
}

const formatRate = (rate: number) => `$${Number(rate.toFixed(2))}`;

export function formatModelPrice(pricing: Pricing): string {
  return `${formatRate(pricing.input)} / ${formatRate(pricing.output)} per MTok`;
}

export { PROJECT_SHORTCUTS, ROLE_SHORTCUTS };

export function useNewSessionModal(
  onCreate: (
    projectId: string,
    baseBranch: string,
    model: string,
    role: string,
  ) => void,
) {
  const dispatch = useAppDispatch();
  const projects = useAppSelector((s) => s.projects);
  const activeProjectId = useAppSelector(selectActiveProjectId);
  const models = useAppSelector(selectModels);
  const defaultModel = useAppSelector(selectDefaultModel);

  const [projectOverride, setProjectOverride] = useState<string | null>(null);
  const selectedProjectId = projectOverride ?? activeProjectId ?? "";
  const [modelOverride, setModelOverride] = useState<string | null>(null);
  const model = modelOverride ?? defaultModel ?? models[0]?.key ?? "";

  const modelOptions: ModelOption[] = useMemo(
    () => models.map((m, i) => ({
      value: m.key,
      label: m.label,
      provider: m.provider,
      price: formatModelPrice(m.pricing),
      shortcut: MODEL_SHORTCUTS[i] ?? null,
    })),
    [models],
  );

  const [role, setRole] = useState("generalist");
  const [baseBranchOverride, setBaseBranchOverride] = useState<string | null>(null);

  const projectBranches = useAppSelector((s) => selectProjectBranches(s, selectedProjectId));
  const projectRoles = useAppSelector((s) => selectProjectRoles(s, selectedProjectId));

  useEffect(() => {
    if (!selectedProjectId) return;
    void dispatch(loadProjectRoles({ projectId: selectedProjectId }));
    void dispatch(loadProjectBranches({ projectId: selectedProjectId }));
  }, [dispatch, selectedProjectId]);

  useOnChange(selectedProjectId, () => {
    setRole("generalist");
    setBaseBranchOverride(null);
  });

  const branches = projectBranches.data.branches;
  const branchesLoading = projectBranches.loading;
  const baseBranch = baseBranchOverride ?? projectBranches.data.current ?? branches[0] ?? "";

  const projectOptions = projects.ids.map((id: string) => ({
    value: id,
    label: projects.entities[id]?.name ?? id,
  }));

  const roleOptions = projectRoles.data.map((r) => ({
    value: r.id,
    label: r.name,
  }));

  const canSubmit = Boolean(selectedProjectId) && Boolean(baseBranch) && Boolean(model);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Enter" && canSubmit) {
        e.preventDefault();
        onCreate(selectedProjectId, baseBranch, model, role);
        return;
      }
      const key = e.key.toLowerCase();
      const modelMatch = modelOptions.find((m) => m.shortcut === key);
      if (modelMatch) { e.preventDefault(); setModelOverride(modelMatch.value); return; }
      if (key === "q" || key === "w" || key === "e" || key === "r" || key === "t") {
        e.preventDefault();
        const idx = PROJECT_SHORTCUTS.indexOf(key);
        if (idx < projectOptions.length) setProjectOverride(projectOptions[idx].value);
        return;
      }
      if (key === "a" || key === "s" || key === "d" || key === "f" || key === "g") {
        e.preventDefault();
        const idx = ROLE_SHORTCUTS.indexOf(key);
        if (idx < roleOptions.length) setRole(roleOptions[idx].value);
        return;
      }
    },
    [selectedProjectId, baseBranch, canSubmit, model, role, onCreate, modelOptions, projectOptions, roleOptions],
  );

  return {
    selectedProjectId, setSelectedProjectId: setProjectOverride,
    model, setModel: setModelOverride,
    modelOptions,
    role, setRole,
    baseBranch, setBaseBranch: setBaseBranchOverride,
    branches, branchesLoading,
    projectOptions, roleOptions,
    canSubmit,
    handleKeyDown,
  };
}
