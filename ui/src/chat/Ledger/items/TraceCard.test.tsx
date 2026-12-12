import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { configureStore } from "@reduxjs/toolkit";
import { Provider } from "react-redux";
import messagesReducer from "@/store/messagesSlice";
import { TraceCard } from "./TraceCard";
import { Inspector } from "../Inspector";
import { LedgerProvider } from "../LedgerContext";
import type { LedgerCall } from "../ledgerModel";

vi.mock("@/chat/MarkdownContent", () => ({
  MarkdownContent: ({ text }: { text: string }) => <div>{text}</div>,
}));

function makeCall(overrides: Partial<LedgerCall> = {}): LedgerCall {
  const output = { text: "hello world", lines: 1, chars: 11, images: [], ...overrides.output };
  return {
    id: "t1",
    tool: "cmd",
    label: "Command",
    form: "command",
    status: "ok",
    input: "echo hello",
    headline: "echo hello",
    preview: "echo hello",
    invocations: [],
    ...overrides,
    output,
  };
}

function renderTrace(c: LedgerCall, live = false) {
  const store = configureStore({ reducer: { messages: messagesReducer } });
  return render(
    <Provider store={store}>
      <LedgerProvider viewportRef={{ current: null }} live={live}>
        <TraceCard call={c} />
        <Inspector />
      </LedgerProvider>
    </Provider>,
  );
}

describe("TraceCard", () => {
  it("consolidates command header with a single inspector trigger and no repeated command label", () => {
    renderTrace(makeCall({
      invocations: [{
        id: "inv-1",
        parent_tool_use_id: "t1",
        tool_name: "activate_skill",
        params: { name: "conducting-simulations" },
        status: "ok",
        exit_code: 0,
        stdout: "ok",
        stderr: "",
        stdout_size: 2,
        stderr_size: 0,
        started_at: "2025-01-01T00:00:00.000Z",
        finished_at: "2025-01-01T00:00:00.037Z",
        decided_by: "policy",
        denial_reason: null,
      }],
    }));

    expect(screen.getByText("Command")).toBeTruthy();
    expect(screen.queryByText(/^command$/)).toBeNull();
    expect(screen.queryByText(/1 invocation/)).toBeNull();
    expect(screen.getByText("tool invocations")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /inspector/ })).toHaveLength(1);
  });

  it("wraps output by default and toggles wrapping cleanly", () => {
    const { container } = renderTrace(makeCall({ output: { text: "long output line", lines: 1, chars: 16, images: [] } }));
    const wrapBtn = screen.getByRole("button", { name: "wrap" });
    const pres = container.querySelectorAll("pre");
    const outputPre = pres[pres.length - 1];

    expect(wrapBtn.getAttribute("aria-pressed")).toBe("true");
    expect(outputPre.className).toContain("wrap");

    fireEvent.click(wrapBtn);
    expect(wrapBtn.getAttribute("aria-pressed")).toBe("false");
    expect(outputPre.className).not.toContain("wrap");
  });

  it("toggles the inspector panel from the header", () => {
    renderTrace(makeCall());
    expect(screen.queryByRole("complementary")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /inspector/ }));
    expect(screen.getByRole("complementary")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /inspector/ }));
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("shows an ellipsis and full token estimate when a streaming command is truncated", () => {
    renderTrace(makeCall({
      status: "pending",
      writing: true,
      input: "echo truncated",
      inputTruncated: true,
      inputTokens: 2800,
      output: { text: "", lines: 0, chars: 0, images: [] },
    }), true);

    expect(screen.getByText("~2.8k tok")).toBeTruthy();
    expect(screen.getByText(/…/)).toBeTruthy();
    expect(screen.getByText("writing")).toBeTruthy();
  });

  describe("queued streaming call", () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it("freezes the elapsed timer and omits waiting-for-output and cursor", () => {
      const startedAt = Date.now();
      const stoppedAt = startedAt + 12_000;
      vi.setSystemTime(startedAt + 40_000);
      renderTrace(makeCall({
        status: "pending",
        writing: false,
        queued: true,
        startedAt,
        stoppedAt,
        output: { text: "", lines: 0, chars: 0, images: [] },
      }), true);

      expect(screen.getByText("queued")).toBeTruthy();
      expect(screen.getByText("· 12s")).toBeTruthy();
      expect(screen.queryByText("waiting for output")).toBeNull();

      act(() => vi.advanceTimersByTime(15_000));
      expect(screen.getByText("· 12s")).toBeTruthy();
    });
  });
});
