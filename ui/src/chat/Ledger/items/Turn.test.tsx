import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { configureStore } from "@reduxjs/toolkit";
import { Provider } from "react-redux";
import messagesReducer, { upsertInvocation } from "@/store/messagesSlice";
import uiReducer, { setLedgerMode, type LedgerMode } from "@/store/uiSlice";
import type { ToolInvocation } from "@/types/api";
import { Inspector } from "../Inspector";
import { LedgerProvider } from "../LedgerContext";
import { Turn } from "./Turn";
import type { LedgerCall } from "../ledgerModel";

vi.mock("@/chat/MarkdownContent", () => ({
  MarkdownContent: ({ text }: { text: string }) => <div>{text}</div>,
}));

function call(overrides: Partial<LedgerCall> = {}): LedgerCall {
  return {
    id: "t1",
    tool: "cmd",
    label: "Command",
    form: "command",
    status: "ok",
    input: "ls -la",
    headline: "ls -la",
    preview: "ls -la",
    invocations: [],
    output: { text: "file-a\nfile-b", lines: 2, chars: 13, images: [] },
    ...overrides,
  };
}

function makeStore(mode: LedgerMode) {
  const store = configureStore({ reducer: { messages: messagesReducer, ui: uiReducer } });
  store.dispatch(setLedgerMode(mode));
  return store;
}

const renderTurn = (props: Partial<Parameters<typeof Turn>[0]> = {}, store = makeStore("summary")) =>
  render(
    <Provider store={store}>
      <LedgerProvider viewportRef={{ current: null }} live>
        <Turn thinking={[]} text={["Done."]} calls={[call()]} {...props} />
        <Inspector />
      </LedgerProvider>
    </Provider>,
  );

const taskwellPage = "# Ledger trace mode\n" + "Rows render inline under the command.\n".repeat(40);

function invocation(overrides: Partial<ToolInvocation> = {}): ToolInvocation {
  return {
    id: "i1", parent_tool_use_id: "t1", tool_name: "mcp",
    params: {
      action: "exec", server: "taskwell", tool: "taskwell-fetch",
      arguments: { id: "0123456789abcdef0123456789abcdef" },
    },
    status: "ok", exit_code: 0,
    started_at: "2025-01-01T00:00:00.000Z", finished_at: "2025-01-01T00:00:01.200Z",
    stdout: taskwellPage, stderr: "", stdout_size: taskwellPage.length, stderr_size: 0,
    decided_by: "policy", denial_reason: null,
    ...overrides,
  };
}

describe("Turn in trace mode", () => {
  const cmd = 'mcp taskwell taskwell-fetch \'{"id":"0123456789abcdef0123456789abcdef"}\' > /tmp/page.md\nwc -l /tmp/page.md';

  it("shows the command, its invocations as rows, then the output, without a fold caret", () => {
    renderTurn({
      calls: [call({
        input: cmd,
        invocations: [invocation()],
        output: { text: "41 /tmp/page.md", lines: 1, chars: 15, images: [] },
      })],
    }, makeStore("trace"));
    expect(screen.queryByLabelText("Expand calls")).toBeNull();
    expect(screen.getByText(/wc -l \/tmp\/page.md/)).toBeTruthy();
    const rows = screen.getByTestId("invocations");
    expect(rows.textContent).toContain("taskwell");
    expect(rows.textContent).toContain("taskwell-fetch");
    expect(rows.textContent).toContain("0123456789abcdef0123456789abcdef");
    expect(rows.textContent).toContain("1.2s");
    expect(screen.getByText("41 /tmp/page.md")).toBeTruthy();
    expect(screen.queryByText(/Rows render inline/)).toBeNull();
  });

  it("opens an invocation to its params and result, with a raw JSON view", () => {
    renderTurn({ calls: [call({ input: cmd, invocations: [invocation()] })] }, makeStore("trace"));
    fireEvent.click(screen.getByRole("button", { expanded: false, name: /taskwell-fetch/ }));
    expect(screen.getByText(/Rows render inline/)).toBeTruthy();
    fireEvent.click(screen.getByText("raw"));
    expect(screen.getByText(/"server": "taskwell"/)).toBeTruthy();
  });

  it("says why a denied invocation was blocked", () => {
    renderTurn({
      calls: [call({
        status: "error",
        invocations: [invocation({ tool_name: "land", params: { message: "x" }, status: "denied", stdout: "", stdout_size: 0, decided_by: "user", denial_reason: "tests first" })],
      })],
    }, makeStore("trace"));
    expect(screen.getByText("denied · user")).toBeTruthy();
    expect(screen.getByText("tests first")).toBeTruthy();
  });

  it("shows a running call's live invocations and an approval wait", () => {
    const store = makeStore("trace");
    store.dispatch(upsertInvocation(invocation({ status: "awaiting_approval", finished_at: null, stdout: "", stdout_size: 0 })));
    renderTurn({ calls: [call({ status: "pending", input: cmd, startedAt: Date.now() })] }, store);
    expect(screen.getAllByText("awaiting approval").length).toBeGreaterThan(0);
    expect(screen.getByTestId("invocations").textContent).toContain("taskwell-fetch");
    expect(screen.getByText(/waiting for output/)).toBeTruthy();
  });
});

describe("Turn", () => {
  it("shows a failed call's stderr under its folded row", () => {
    const text = "[stderr]\ncommand not found: mcp\n[exit 127]";
    renderTurn({
      calls: [call({ status: "error", output: { text, lines: 3, chars: text.length, images: [], stderr: "command not found: mcp" } })],
    });
    expect(screen.getByTestId("stderr").textContent).toContain("command not found: mcp");
    expect(screen.queryByText(/\[exit 127\]/)).toBeNull();
  });

  it("folds calls to one line each, prose intact", () => {
    renderTurn();
    expect(screen.getByText("Done.")).toBeTruthy();
    expect(screen.getByText("ls -la")).toBeTruthy();
    expect(screen.getByText("exit 0")).toBeTruthy();
    expect(screen.queryByText(/file-a/)).toBeNull();
  });

  it("expands to full cards from the turn caret", () => {
    renderTurn();
    fireEvent.click(screen.getByLabelText("Expand calls"));
    expect(screen.getByText(/file-a/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Fold calls"));
    expect(screen.queryByText(/file-a/)).toBeNull();
  });

  it("never folds a subagent answer", () => {
    renderTurn({
      calls: [call({ id: "s1", tool: "review", label: "review", form: "subagent", headline: "review the branch", output: { text: "Looks good.", lines: 1, chars: 11, images: [] } })],
    });
    expect(screen.getByText("Looks good.")).toBeTruthy();
    expect(screen.queryByLabelText("Expand calls")).toBeNull();
  });

  it("tucks finished thinking into a thought pill that opens in the Inspector in summary mode", () => {
    renderTurn({
      messageId: "m1",
      sequence: 3,
      thinking: ["First check the ledger. Then remove quiet folding."],
    });
    expect(screen.queryByText(/First check the ledger/)).toBeNull();
    const pill = screen.getByRole("button", { name: /thought · ~\d+ tok/ });
    fireEvent.click(pill);
    const panel = screen.getByRole("complementary", { name: "Thinking detail" });
    expect(panel.textContent).toContain("First check the ledger. Then remove quiet folding.");
    expect(panel.textContent).toContain("Thought #3");
  });

  it("keeps finished thinking inline in trace mode", () => {
    renderTurn(
      { thinking: ["Trace mode keeps thinking inline."] },
      makeStore("trace"),
    );
    expect(screen.queryByRole("button", { name: /thought ·/ })).toBeNull();
    expect(screen.getByText("Trace mode keeps thinking inline.")).toBeTruthy();
  });

  it("renders a git-delta strip for /app and /harness and opens the diff inspector", () => {
    renderTurn({
      messageId: "m2",
      sequence: 4,
      gitDelta: {
        repos: [
          {
            repo: "app",
            files: [{ path: "ui/src/chat/Ledger/items/Turn.tsx", status: "M", added: 18, deleted: 6 }],
            diff: "diff --git a/Turn.tsx b/Turn.tsx\n+added line\n-removed line",
          },
          {
            repo: "harness",
            files: [{ path: "config.py", status: "A", added: 5, deleted: 0 }],
            commits: [{ sha: "a1b2c3d", subject: "tune harness" }],
          },
        ],
      },
    });
    const strip = screen.getByRole("button", { name: /Turn\.tsx/ });
    expect(strip.textContent).toContain("+18");
    expect(strip.textContent).toContain("-6");
    expect(strip.textContent).toContain("harness");
    expect(strip.textContent).toContain("tune harness");

    fireEvent.click(strip);
    const panel = screen.getByRole("complementary", { name: "Changes detail" });
    expect(panel.textContent).toContain("/app");
    expect(panel.textContent).toContain("/harness");
    expect(panel.textContent).toContain("+added line");
    expect(panel.textContent).toContain("a1b2c3d");
  });
});
