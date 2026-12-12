import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { Pricing } from "@/api/system";
import type { Effort } from "@/types/api";
import { useOnChange } from "@/hooks/useOnChange";
import { useAppDispatch, useAppSelector } from "@/store";
import { selectActiveProjectId } from "@/store/selectors";
import {
  selectDefaultModel,
  selectDefaultProject,
  selectDefaultRole,
  selectModels,
} from "@/store/uiSlice";
import {
  loadProjectBranches,
  loadProjectRoles,
  selectProjectBranches,
  selectProjectRoles,
} from "@/store/projectsSlice";

export const PAGE_SIZE = 5;
const MODEL_SHORTCUTS = "12345";
export const PROJECT_SHORTCUTS = "qwert";
export const ROLE_SHORTCUTS = "asdfg";

export interface OptionItem {
  value: string;
  label: string;
  shortcut: string | null;
}

export interface ModelOption extends OptionItem {
  provider: string;
  price: string;
}

export interface ColumnPager {
  page: number;
  totalPages: number;
  setPage: (page: number) => void;
  prevPage: () => void;
  nextPage: () => void;
}

const formatRate = (rate: number) => `$${Number(rate.toFixed(2))}`;

export function formatModelPrice(pricing: Pricing): string {
  return `${formatRate(pricing.input)} / ${formatRate(pricing.output)} per MTok`;
}

function useColumnPage<T>(
  allItems: readonly T[],
  getKey: (item: T) => string,
  selectedValue: string,
): { visibleItems: T[]; pager: ColumnPager } {
  const totalPages = Math.max(1, Math.ceil(allItems.length / PAGE_SIZE));
  const selectedIndex = allItems.findIndex((item) => getKey(item) === selectedValue);
  const selectedPage = selectedIndex >= 0 ? Math.floor(selectedIndex / PAGE_SIZE) : 0;
  const [pageState, setPageState] = useState(selectedPage);

  useOnChange(selectedValue, () => {
    if (selectedIndex >= 0) {
      setPageState(selectedPage);
    }
  });

  useOnChange(selectedPage, () => {
    setPageState(selectedPage);
  });

  const page = Math.min(Math.max(0, pageState), totalPages - 1);
  const visibleItems = useMemo(
    () => allItems.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE),
    [allItems, page],
  );
  const setPage = useCallback(
    (next: number) => {
      setPageState(Math.min(Math.max(0, next), totalPages - 1));
    },
    [totalPages],
  );
  const prevPage = useCallback(() => {
    setPageState((curr) => Math.max(0, Math.min(curr, totalPages - 1) - 1));
  }, [totalPages]);
  const nextPage = useCallback(() => {
    setPageState((curr) => Math.min(totalPages - 1, Math.max(0, curr) + 1));
  }, [totalPages]);

  const pager = useMemo(
    () => ({ page, totalPages, setPage, prevPage, nextPage }),
    [page, totalPages, setPage, prevPage, nextPage],
  );
  return { visibleItems, pager };
}

const getOptionValue = (item: { value: string }) => item.value;

export function useNewSessionModal(
  onCreate: (
    projectId: string,
    baseBranch: string,
    model: string,
    role: string,
    effort?: Effort | null,
  ) => void,
) {
  const dispatch = useAppDispatch();
  const projects = useAppSelector((s) => s.projects);
  const activeProjectId = useAppSelector(selectActiveProjectId);
  const models = useAppSelector(selectModels);
  const defaultModel = useAppSelector(selectDefaultModel);
  const defaultRole = useAppSelector(selectDefaultRole);
  const defaultProject = useAppSelector(selectDefaultProject);

  const configuredDefaultProject =
    defaultProject && projects.entities[defaultProject] ? defaultProject : null;

  const [projectOverride, setProjectOverride] = useState<string | null>(null);
  const selectedProjectId =
    projectOverride ?? configuredDefaultProject ?? activeProjectId ?? projects.ids[0] ?? "";

  const [modelOverride, setModelOverride] = useState<string | null>(null);
  const model = modelOverride ?? defaultModel ?? models[0]?.key ?? "";

  const [effortOverride, setEffortOverride] = useState<Effort | null>(null);
  const selectedModelInfo = useMemo(
    () => models.find((m) => m.key === model),
    [models, model],
  );
  const supportedEfforts = useMemo(
    () => selectedModelInfo?.supported_efforts ?? [],
    [selectedModelInfo],
  );
  const defaultEffort = selectedModelInfo?.default_effort ?? null;
  const effort: Effort | null =
    effortOverride && supportedEfforts.includes(effortOverride)
      ? effortOverride
      : null;

  const [roleOverride, setRoleOverride] = useState<string | null>(null);
  const [baseBranchOverride, setBaseBranchOverride] = useState<string | null>(null);

  const projectBranches = useAppSelector((s) => selectProjectBranches(s, selectedProjectId));
  const projectRoles = useAppSelector((s) => selectProjectRoles(s, selectedProjectId));

  const role =
    roleOverride ?? defaultRole ?? projectRoles.data[0]?.id ?? "generalist";

  useEffect(() => {
    if (!selectedProjectId) return;
    void dispatch(loadProjectRoles({ projectId: selectedProjectId }));
    void dispatch(loadProjectBranches({ projectId: selectedProjectId }));
  }, [dispatch, selectedProjectId]);

  useOnChange(selectedProjectId, () => {
    setRoleOverride(null);
    setBaseBranchOverride(null);
  });

  const branches = projectBranches.data.branches;
  const branchesLoading = projectBranches.loading;
  const baseBranch = baseBranchOverride ?? projectBranches.data.current ?? branches[0] ?? "";

  const allProjectOptions = useMemo(
    () =>
      projects.ids.map((id: string) => ({
        value: id,
        label: projects.entities[id]?.name ?? id,
      })),
    [projects.ids, projects.entities],
  );

  const allModelOptions = useMemo(
    () =>
      models.map((m) => ({
        value: m.key,
        label: m.label,
        provider: m.provider,
        price: formatModelPrice(m.pricing),
      })),
    [models],
  );

  const allRoleOptions = useMemo(
    () =>
      projectRoles.data.map((r) => ({
        value: r.id,
        label: r.name,
      })),
    [projectRoles.data],
  );

  const { visibleItems: visibleProjects, pager: projectPager } = useColumnPage(
    allProjectOptions,
    getOptionValue,
    selectedProjectId,
  );
  const { visibleItems: visibleModels, pager: modelPager } = useColumnPage(
    allModelOptions,
    getOptionValue,
    model,
  );
  const { visibleItems: visibleRoles, pager: rolePager } = useColumnPage(
    allRoleOptions,
    getOptionValue,
    role,
  );

  const projectOptions: OptionItem[] = useMemo(
    () =>
      visibleProjects.map((opt, i) => ({
        ...opt,
        shortcut: PROJECT_SHORTCUTS[i] ?? null,
      })),
    [visibleProjects],
  );

  const modelOptions: ModelOption[] = useMemo(
    () =>
      visibleModels.map((opt, i) => ({
        ...opt,
        shortcut: MODEL_SHORTCUTS[i] ?? null,
      })),
    [visibleModels],
  );

  const roleOptions: OptionItem[] = useMemo(
    () =>
      visibleRoles.map((opt, i) => ({
        ...opt,
        shortcut: ROLE_SHORTCUTS[i] ?? null,
      })),
    [visibleRoles],
  );

  const canSubmit = Boolean(selectedProjectId) && Boolean(baseBranch) && Boolean(model);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Enter" && canSubmit) {
        e.preventDefault();
        onCreate(selectedProjectId, baseBranch, model, role, effort);
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const key = e.key.toLowerCase();
      const modelMatch = modelOptions.find((m) => m.shortcut === key);
      if (modelMatch) {
        e.preventDefault();
        setModelOverride(modelMatch.value);
        return;
      }
      const projectMatch = projectOptions.find((p) => p.shortcut === key);
      if (projectMatch) {
        e.preventDefault();
        setProjectOverride(projectMatch.value);
        return;
      }
      const roleMatch = roleOptions.find((r) => r.shortcut === key);
      if (roleMatch) {
        e.preventDefault();
        setRoleOverride(roleMatch.value);
        return;
      }
    },
    [
      selectedProjectId,
      baseBranch,
      canSubmit,
      model,
      role,
      effort,
      onCreate,
      modelOptions,
      projectOptions,
      roleOptions,
    ],
  );

  return {
    selectedProjectId,
    setSelectedProjectId: setProjectOverride,
    model,
    setModel: setModelOverride,
    modelOptions,
    modelPager,
    effort,
    setEffort: setEffortOverride,
    supportedEfforts,
    defaultEffort,
    role,
    setRole: setRoleOverride,
    roleOptions,
    rolePager,
    baseBranch,
    setBaseBranch: setBaseBranchOverride,
    branches,
    branchesLoading,
    projectOptions,
    projectPager,
    canSubmit,
    handleKeyDown,
  };
}
