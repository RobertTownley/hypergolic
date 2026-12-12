import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, fireEvent, screen, waitFor } from "@testing-library/react";
import { Provider } from "react-redux";
import { BuildingBlocks } from "./BuildingBlocks";
import * as catalogApi from "@/api/catalog";
import * as filesApi from "@/api/files";
import { setActiveSession, upsertSession } from "@/store/sessionsSlice";
import { createTestStore, makeSession } from "@/test/fixtures";
import type { BuildingBlock } from "@/types/api";

vi.mock("@/api/catalog");
vi.mock("@/api/files");

const layout = { container: "", sidebar: "", mainContent: "" };

function block(overrides: Partial<BuildingBlock>): BuildingBlock {
  return {
    kind: "skill", id: "x", name: "X", description: "", tags: [], origin: "app", builtin: false,
    content: "", language: "markdown", path: "/harness/x.md", content_is_file: true,
    harness_path: "x.md", details: {}, relations: [], ...overrides,
  };
}

const taskwell = block({
  id: "taskwell",
  name: "Taskwell",
  description: "Track tickets",
  path: "/harness/skills/taskwell/prompt.md",
  harness_path: "skills/taskwell/prompt.md",
  content: "# Taskwell\nintro\n## Tickets\nMove to In Review\nMove to Done\n",
  relations: [{ label: "tool", ref: { kind: "tool", id: "taskwell-cli" } }],
});
const cli = block({ kind: "tool", id: "taskwell-cli", name: "Taskwell CLI", builtin: true, content_is_file: false });

function renderBlocks({ withSession = true } = {}) {
  const store = createTestStore();
  if (withSession) {
    store.dispatch(upsertSession(makeSession({ id: "s-1" })));
    store.dispatch(setActiveSession("s-1"));
  }
  render(<Provider store={store}><BuildingBlocks layout={layout} /></Provider>);
  return store;
}

function codeSelections(store: ReturnType<typeof createTestStore>) {
  return store.getState().ui.drafts["s-1"]?.codeSelections ?? [];
}

describe("BuildingBlocks", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(catalogApi.fetchCatalog).mockResolvedValue([taskwell, cli]);
    vi.mocked(filesApi.fetchHarnessFileTree).mockResolvedValue({ session_id: "harness", root: "/h", tree: [] });
  });

  it("defaults to the catalog and switches to harness source", async () => {
    renderBlocks();
    expect(await screen.findByText("taskwell")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Harness Source Code/ }));
    await waitFor(() => expect(screen.getByLabelText("Harness files")).toBeTruthy());
  });

  it("filters by text and by kind", async () => {
    renderBlocks();
    await screen.findByText("taskwell");
    fireEvent.change(screen.getByLabelText("Filter building blocks"), { target: { value: "cli" } });
    expect(screen.queryByText("Track tickets")).toBeNull();
    fireEvent.change(screen.getByLabelText("Filter building blocks"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /Tools/ }));
    expect(document.querySelector("[data-block='skill:taskwell']")).toBeNull();
    expect(document.querySelector("[data-block='tool:taskwell-cli']")).not.toBeNull();
  });

  it("attaches a markdown section as a code selection naming the file", async () => {
    const store = renderBlocks();
    fireEvent.click(await screen.findByText("taskwell"));
    fireEvent.click(screen.getByLabelText('Attach section "Tickets"'));
    expect(codeSelections(store)).toHaveLength(1);
    expect(codeSelections(store)[0].selection).toEqual({
      filePath: "/harness/skills/taskwell/prompt.md",
      startLine: 3,
      endLine: 5,
      content: "## Tickets\nMove to In Review\nMove to Done",
      language: "markdown",
    });
  });

  it("shows markdown rendered by default and wraps long lines in the lines view", async () => {
    renderBlocks();
    fireEvent.click(await screen.findByText("taskwell"));
    expect(screen.getByRole("radio", { name: "Rendered" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("radio", { name: "Lines" }));
    const line = await screen.findByText("Move to Done", { exact: false });
    expect(line.closest<HTMLElement>("[style*='pre-wrap']")).not.toBeNull();
  });

  it("attaches the whole block", async () => {
    const store = renderBlocks();
    fireEvent.click(await screen.findByText("taskwell"));
    fireEvent.click(screen.getByLabelText("Attach all of taskwell"));
    expect(codeSelections(store)[0].selection).toMatchObject({ startLine: 1, endLine: 5 });
  });

  it("disables attaching without an active session", async () => {
    renderBlocks({ withSession: false });
    fireEvent.click(await screen.findByText("taskwell"));
    expect((screen.getByLabelText("Attach all of taskwell") as HTMLButtonElement).disabled).toBe(true);
  });

  it("navigates relations and opens source in the source tab", async () => {
    const store = renderBlocks();
    fireEvent.click(await screen.findByText("taskwell"));
    fireEvent.click(screen.getByTitle("tool: tool taskwell-cli"));
    expect(store.getState().catalog.selected).toEqual({ kind: "tool", id: "taskwell-cli" });

    fireEvent.click(document.querySelector("[data-block='skill:taskwell']")!);
    fireEvent.click(screen.getByRole("button", { name: /Source/ }));
    expect(store.getState().catalog.view).toBe("source");
    expect(store.getState().harness.selectedPath).toBe("skills/taskwell/prompt.md");
    expect(store.getState().harness.expandedPaths).toEqual(expect.arrayContaining(["skills", "skills/taskwell"]));
  });
});
