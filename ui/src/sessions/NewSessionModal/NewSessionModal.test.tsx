import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, fireEvent } from "@testing-library/react";
import { Provider } from "react-redux";
import { NewSessionModal } from "./NewSessionModal";
import { loadSystemConfig } from "@/store/uiSlice";
import { createTestStore, makeProject } from "@/test/fixtures";
import * as projectsApi from "@/api/projects";
import * as sessionsApi from "@/api/sessions";
import type { RoleInfo } from "@/types/api";

vi.mock("@/api/projects", () => ({
  fetchProjects: vi.fn(),
  fetchProjectBranches: vi.fn(),
}));

vi.mock("@/api/sessions", () => ({
  fetchRoles: vi.fn(),
}));

const fetchProjectBranches = vi.mocked(projectsApi.fetchProjectBranches);
const fetchRoles = vi.mocked(sessionsApi.fetchRoles);

const pricing = { input: 3, output: 15, cache_write: 3.75, cache_read: 0.3 };

const roles: RoleInfo[] = [
  { id: "generalist", name: "Generalist", source: "harness" },
  { id: "worker", name: "Worker", source: "harness" },
  { id: "researcher", name: "Researcher", source: "harness" },
  { id: "reviewer", name: "Reviewer", source: "harness" },
  { id: "editor", name: "Editor", source: "harness" },
];

beforeEach(() => {
  fetchProjectBranches.mockResolvedValue({
    project_id: "p1",
    branches: ["main"],
    current: "main",
  });
  fetchRoles.mockResolvedValue(roles);
});

describe("NewSessionModal", () => {
  it("renders pagination controls only for columns with more than 5 items and navigates pages", async () => {
    const projects = Array.from({ length: 9 }, (_, i) =>
      makeProject({ id: `p${i + 1}`, name: `Project ${i + 1}` }),
    );
    const models = Array.from({ length: 7 }, (_, i) => ({
      key: `m${i + 1}`,
      label: `Model ${i + 1}`,
      provider: "Anthropic",
      pricing,
      is_default: i === 0,
    }));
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
    store.dispatch(
      loadSystemConfig.fulfilled(
        {
          models,
          default_role: "generalist",
          default_project: "p1",
          truncate_token_threshold: 40000,
          working_hours: null,
        },
        "req-1",
      ),
    );

    const { getByLabelText, queryByLabelText, getByText, queryByText } = render(
      <Provider store={store}>
        <NewSessionModal onClose={vi.fn()} onCreate={vi.fn()} />
      </Provider>,
    );

    await vi.waitFor(() => {
      expect(getByText("Generalist")).toBeDefined();
    });

    expect(getByLabelText("Next project page")).toBeDefined();
    expect(getByLabelText("Next model page")).toBeDefined();
    expect(queryByLabelText("Next role page")).toBeNull();

    expect(getByText("Project 5")).toBeDefined();
    expect(queryByText("Project 6")).toBeNull();

    fireEvent.click(getByLabelText("Next project page"));
    expect(queryByText("Project 5")).toBeNull();
    expect(getByText("Project 6")).toBeDefined();
    expect(getByText("Project 9")).toBeDefined();
  });
});
