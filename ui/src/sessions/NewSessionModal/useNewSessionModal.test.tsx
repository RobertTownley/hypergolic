import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { Provider } from "react-redux";
import { useNewSessionModal, PAGE_SIZE } from "./useNewSessionModal";
import { loadSystemConfig } from "@/store/uiSlice";
import { setActiveSession, upsertSession } from "@/store/sessionsSlice";
import { createTestStore, makeProject, makeSession, type TestStore } from "@/test/fixtures";
import * as projectsApi from "@/api/projects";
import * as sessionsApi from "@/api/sessions";
import type { Project, RoleInfo } from "@/types/api";
import type { ModelInfo } from "@/api/system";

vi.mock("@/api/projects", () => ({
  fetchProjects: vi.fn(),
  fetchProjectBranches: vi.fn(),
}));

vi.mock("@/api/sessions", () => ({
  fetchRoles: vi.fn(),
}));

const fetchProjectBranches = vi.mocked(projectsApi.fetchProjectBranches);
const fetchRoles = vi.mocked(sessionsApi.fetchRoles);

const sampleRoles: RoleInfo[] = [
  { id: "generalist", name: "Generalist", source: "built-in" },
  { id: "reviewer", name: "Reviewer", source: "project" },
];

function makeStore(
  activeProject: string | null = null,
  projects: Project[] = [
    makeProject({ id: "p1", name: "Alpha" }),
    makeProject({ id: "p2", name: "Beta" }),
  ],
): TestStore {
  const store = createTestStore({
    projects: {
      entities: Object.fromEntries(projects.map((p) => [p.id, p])),
      ids: projects.map((p) => p.id),
      initialized: true,
      loading: false,
      error: null,
      branchesByProjectId: {},
      rolesByProjectId: {},
    },
  });
  if (activeProject) {
    store.dispatch(upsertSession(makeSession({ id: `sess-${activeProject}`, project_id: activeProject })));
    store.dispatch(setActiveSession(`sess-${activeProject}`));
  }
  return store;
}

function wrapper(store: TestStore) {
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return <Provider store={store}>{children}</Provider>;
  };
}

function renderModalHook(store: TestStore) {
  return renderHook(() => useNewSessionModal(vi.fn()), { wrapper: wrapper(store) });
}

const flush = () => act(async () => {});

const pricing = { input: 3, output: 15, cache_write: 3.75, cache_read: 0.3 };

const makeModels = (keys: string[], defaultKey: string): ModelInfo[] =>
  keys.map((key) => ({ key, label: `Model ${key}`, provider: "Anthropic", pricing, is_default: key === defaultKey }));

const configArrived = (
  defaultKey: string,
  keys = ["sonnet", "haiku", "opus", "fable"],
  defaults: { defaultRole?: string; defaultProject?: string | null } = {},
) =>
  loadSystemConfig.fulfilled(
    {
      models: makeModels(keys, defaultKey),
      default_role: defaults.defaultRole ?? "generalist",
      default_project: defaults.defaultProject ?? null,
      truncate_token_threshold: 40000,
      working_hours: null,
    },
    "req-1",
  );

const keyDown = (key: string) =>
  ({ key, target: document.createElement("div"), preventDefault: vi.fn() }) as unknown as React.KeyboardEvent;

beforeEach(() => {
  fetchProjectBranches.mockReset();
  fetchRoles.mockReset();
  fetchProjectBranches.mockImplementation(async (projectId: string) => ({
    project_id: projectId,
    branches: projectId === "p1" ? ["main", "dev"] : ["trunk"],
    current: projectId === "p1" ? "main" : "trunk",
  }));
  fetchRoles.mockResolvedValue(sampleRoles);
});

describe("useNewSessionModal — override-or-derive", () => {
  it("model, role, and project follow configured defaults until overridden", async () => {
    const store = makeStore("p1");
    const { result } = renderModalHook(store);
    await flush();

    expect(result.current.model).toBe("");
    expect(result.current.role).toBe("generalist");
    expect(result.current.selectedProjectId).toBe("p1");
    expect(result.current.canSubmit).toBe(false);

    act(() => {
      store.dispatch(
        configArrived("sonnet", ["sonnet", "haiku", "opus", "fable"], {
          defaultRole: "reviewer",
          defaultProject: "p2",
        }),
      );
    });
    await flush();

    expect(result.current.model).toBe("sonnet");
    expect(result.current.role).toBe("reviewer");
    expect(result.current.selectedProjectId).toBe("p2");

    act(() => {
      result.current.setSelectedProjectId("p1");
    });
    act(() => {
      result.current.setModel("haiku");
      result.current.setRole("generalist");
    });
    await flush();

    expect(result.current.model).toBe("haiku");
    expect(result.current.role).toBe("generalist");
    expect(result.current.selectedProjectId).toBe("p1");

    act(() => {
      store.dispatch(
        configArrived("fable", ["fable", "sonnet", "haiku", "opus"], {
          defaultRole: "reviewer",
          defaultProject: "p2",
        }),
      );
    });
    expect(result.current.model).toBe("haiku");
    expect(result.current.role).toBe("generalist");
    expect(result.current.selectedProjectId).toBe("p1");
  });

  it("selectedProjectId follows the active project when no defaultProject is configured", async () => {
    const store = makeStore("p1");
    const { result } = renderModalHook(store);
    await flush();

    expect(result.current.selectedProjectId).toBe("p1");

    act(() => {
      store.dispatch(upsertSession(makeSession({ id: "sess-p2", project_id: "p2" })));
      store.dispatch(setActiveSession("sess-p2"));
    });
    await flush();
    expect(result.current.selectedProjectId).toBe("p2");

    act(() => { result.current.setSelectedProjectId("p1"); });
    await flush();
    act(() => { store.dispatch(setActiveSession("sess-p2")); });
    expect(result.current.selectedProjectId).toBe("p1");
  });
});

describe("useNewSessionModal — pagination (5 per page)", () => {
  it("paginates projects, models, and roles at 5 per page with page-local shortcuts", async () => {
    expect(PAGE_SIZE).toBe(5);
    const projects = Array.from({ length: 9 }, (_, i) =>
      makeProject({ id: `p${i + 1}`, name: `Project ${i + 1}` }),
    );
    const roles: RoleInfo[] = Array.from({ length: 7 }, (_, i) => ({
      id: `r${i + 1}`,
      name: `Role ${i + 1}`,
      source: "harness",
    }));
    const modelKeys = Array.from({ length: 8 }, (_, i) => `m${i + 1}`);
    fetchRoles.mockResolvedValue(roles);

    const store = makeStore(null, projects);
    act(() => {
      store.dispatch(
        configArrived("m1", modelKeys, { defaultRole: "r1", defaultProject: "p1" }),
      );
    });
    const { result } = renderModalHook(store);
    await flush();

    expect(result.current.projectPager.totalPages).toBe(2);
    expect(result.current.projectPager.page).toBe(0);
    expect(result.current.projectOptions.map((o) => o.value)).toEqual(["p1", "p2", "p3", "p4", "p5"]);
    expect(result.current.projectOptions.map((o) => o.shortcut)).toEqual(["q", "w", "e", "r", "t"]);

    expect(result.current.modelPager.totalPages).toBe(2);
    expect(result.current.modelPager.page).toBe(0);
    expect(result.current.modelOptions.map((o) => o.value)).toEqual(["m1", "m2", "m3", "m4", "m5"]);
    expect(result.current.modelOptions.map((o) => o.shortcut)).toEqual(["1", "2", "3", "4", "5"]);

    expect(result.current.rolePager.totalPages).toBe(2);
    expect(result.current.rolePager.page).toBe(0);
    expect(result.current.roleOptions.map((o) => o.value)).toEqual(["r1", "r2", "r3", "r4", "r5"]);
    expect(result.current.roleOptions.map((o) => o.shortcut)).toEqual(["a", "s", "d", "f", "g"]);

    act(() => {
      result.current.projectPager.nextPage();
      result.current.modelPager.nextPage();
      result.current.rolePager.nextPage();
    });

    expect(result.current.projectPager.page).toBe(1);
    expect(result.current.projectOptions.map((o) => o.value)).toEqual(["p6", "p7", "p8", "p9"]);
    expect(result.current.projectOptions.map((o) => o.shortcut)).toEqual(["q", "w", "e", "r"]);

    expect(result.current.modelPager.page).toBe(1);
    expect(result.current.modelOptions.map((o) => o.value)).toEqual(["m6", "m7", "m8"]);
    expect(result.current.modelOptions.map((o) => o.shortcut)).toEqual(["1", "2", "3"]);

    expect(result.current.rolePager.page).toBe(1);
    expect(result.current.roleOptions.map((o) => o.value)).toEqual(["r6", "r7"]);
    expect(result.current.roleOptions.map((o) => o.shortcut)).toEqual(["a", "s"]);

    act(() => {
      result.current.handleKeyDown(keyDown("w"));
    });
    await flush();
    act(() => {
      result.current.handleKeyDown(keyDown("2"));
      result.current.handleKeyDown(keyDown("s"));
    });

    expect(result.current.selectedProjectId).toBe("p7");
    expect(result.current.model).toBe("m7");
    expect(result.current.role).toBe("r7");
  });

  it("opens directly to the page containing the active project when on page 2", async () => {
    const projects = Array.from({ length: 7 }, (_, i) =>
      makeProject({ id: `p${i + 1}`, name: `Project ${i + 1}` }),
    );
    const store = makeStore("p6", projects);
    const { result } = renderModalHook(store);
    await flush();

    expect(result.current.selectedProjectId).toBe("p6");
    expect(result.current.projectPager.page).toBe(1);
    expect(result.current.projectOptions.map((o) => o.value)).toEqual(["p6", "p7"]);
  });
});

describe("useNewSessionModal — store-backed roles and branches", () => {
  it("loads roles and branches via the store and derives the base branch", async () => {
    const store = makeStore("p1");
    act(() => { store.dispatch(configArrived("sonnet")); });
    const { result } = renderModalHook(store);
    await flush();

    expect(fetchRoles).toHaveBeenCalledTimes(1);
    expect(fetchRoles).toHaveBeenCalledWith("p1");
    expect(fetchProjectBranches).toHaveBeenCalledTimes(1);
    expect(fetchProjectBranches).toHaveBeenCalledWith("p1");

    expect(result.current.roleOptions).toEqual([
      { value: "generalist", label: "Generalist", shortcut: "a" },
      { value: "reviewer", label: "Reviewer", shortcut: "s" },
    ]);
    expect(result.current.branches).toEqual(["main", "dev"]);
    expect(result.current.baseBranch).toBe("main");
    expect(result.current.branchesLoading).toBe(false);
    expect(result.current.canSubmit).toBe(true);
  });

  it("does not refetch roles on re-open (static per project); branches refresh", async () => {
    const store = makeStore("p1");
    const first = renderModalHook(store);
    await flush();
    first.unmount();

    const second = renderModalHook(store);
    await flush();

    expect(fetchRoles).toHaveBeenCalledTimes(1);
    expect(fetchProjectBranches).toHaveBeenCalledTimes(2);
    expect(second.result.current.roleOptions.length).toBe(2);
  });

  it("switching projects resets role override back to defaultRole and resets base-branch override", async () => {
    const store = makeStore("p1");
    act(() => {
      store.dispatch(configArrived("sonnet", ["sonnet", "haiku"], { defaultRole: "reviewer" }));
    });
    const { result } = renderModalHook(store);
    await flush();

    act(() => {
      result.current.setBaseBranch("dev");
      result.current.setRole("generalist");
    });
    expect(result.current.baseBranch).toBe("dev");
    expect(result.current.role).toBe("generalist");

    act(() => { result.current.setSelectedProjectId("p2"); });
    await flush();

    expect(result.current.selectedProjectId).toBe("p2");
    expect(result.current.role).toBe("reviewer");
    expect(result.current.baseBranch).toBe("trunk");
    expect(result.current.branches).toEqual(["trunk"]);
    expect(fetchProjectBranches).toHaveBeenCalledWith("p2");
  });

  it("tracks effort per model and clears unsupported effort when switching models", async () => {
    const store = makeStore("p1");
    act(() => {
      store.dispatch(
        loadSystemConfig.fulfilled(
          {
            models: [
              {
                key: "opus",
                label: "Opus",
                provider: "Anthropic",
                pricing,
                is_default: true,
                default_effort: null,
                supported_efforts: ["low", "medium", "high", "xhigh", "max"],
              },
              {
                key: "gemini",
                label: "Gemini",
                provider: "Anthropic",
                pricing,
                is_default: false,
                default_effort: "medium",
                supported_efforts: ["low", "medium", "high"],
              },
              {
                key: "haiku",
                label: "Haiku",
                provider: "Anthropic",
                pricing,
                is_default: false,
                default_effort: null,
                supported_efforts: [],
              },
            ],
            default_role: "generalist",
            default_project: "p1",
            truncate_token_threshold: 40000,
            working_hours: null,
          },
          "req-eff",
        ),
      );
    });
    const onCreate = vi.fn();
    const { result } = renderHook(() => useNewSessionModal(onCreate), { wrapper: wrapper(store) });
    await flush();

    act(() => { result.current.setEffort("max"); });
    expect(result.current.effort).toBe("max");

    act(() => { result.current.setModel("gemini"); });
    expect(result.current.effort).toBeNull();
    expect(result.current.defaultEffort).toBe("medium");

    act(() => { result.current.setEffort("high"); });
    expect(result.current.effort).toBe("high");

    act(() => { result.current.handleKeyDown(keyDown("Enter")); });
    expect(onCreate).toHaveBeenCalledWith("p1", "main", "gemini", "generalist", "high");

    act(() => { result.current.setModel("haiku"); });
    expect(result.current.supportedEfforts).toEqual([]);
    expect(result.current.effort).toBeNull();
  });
});
