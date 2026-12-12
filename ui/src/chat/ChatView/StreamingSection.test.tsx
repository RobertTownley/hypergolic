import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act } from "@testing-library/react";
import { configureStore } from "@reduxjs/toolkit";
import { Provider } from "react-redux";
import messagesReducer, {
  setSessionStreaming,
  startContentBlock,
  appendContentDelta,
  stopContentBlock,
} from "@/store/messagesSlice";
import uiReducer from "@/store/uiSlice";
import { LedgerProvider } from "@/chat/Ledger";
import { StreamingSection } from "./StreamingSection";

vi.mock("@/chat/MarkdownContent", () => ({
  MarkdownContent: ({ text }: { text: string }) => <div>{text}</div>,
  ThrottledMarkdown: ({ text }: { text: string }) => <div>{text}</div>,
}));

function makeStore() {
  return configureStore({
    reducer: {
      messages: messagesReducer,
      ui: uiReducer,
    },
  });
}

function renderStreaming(store = makeStore()) {
  return render(
    <Provider store={store}>
      <LedgerProvider viewportRef={{ current: null }} live>
        <StreamingSection sessionId="s1" isTruncating={false} isRetrying={false} />
      </LedgerProvider>
    </Provider>,
  );
}

describe("StreamingSection", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows a generating indicator once all visible blocks stop and hides it when a new block starts", () => {
    const store = makeStore();
    const t0 = Date.now();
    store.dispatch(setSessionStreaming({ sessionId: "s1", streaming: true }));
    store.dispatch(startContentBlock({
      sessionId: "s1", index: 0, blockType: "tool_call", id: "tu_1", name: "cmd", display_name: "Command", startedAt: t0,
    }));
    store.dispatch(appendContentDelta({
      sessionId: "s1", index: 0, partialJson: '{"command":"echo ', receivedAt: t0 + 50,
    }));

    renderStreaming(store);
    expect(screen.getByText("writing")).toBeTruthy();
    expect(screen.queryByTestId("generating-indicator")).toBeNull();

    act(() => {
      store.dispatch(appendContentDelta({
        sessionId: "s1", index: 0, partialJson: 'hi"}', receivedAt: t0 + 100,
      }));
    });
    expect(screen.getByText("queued")).toBeTruthy();
    expect(screen.getByTestId("generating-indicator")).toBeTruthy();
    expect(screen.getByText("Generating…")).toBeTruthy();

    act(() => vi.advanceTimersByTime(6_000));
    expect(screen.getByText("· 5s")).toBeTruthy();

    act(() => {
      store.dispatch(stopContentBlock({ sessionId: "s1", index: 0, stoppedAt: t0 + 12_000 }));
      store.dispatch(startContentBlock({
        sessionId: "s1", index: 1, blockType: "tool_call", id: "tu_2", name: "cmd", display_name: "Command", startedAt: Date.now(),
      }));
    });
    expect(screen.queryByTestId("generating-indicator")).toBeNull();
    expect(screen.queryByText("· 12s")).toBeNull();
  });

  it("decodes the full command when a long tool call finishes its JSON", () => {
    const store = makeStore();
    const t0 = Date.now();
    const longBody = `${"a".repeat(2500)}END_MARKER`;
    const serialized = JSON.stringify({ command: longBody });
    store.dispatch(setSessionStreaming({ sessionId: "s1", streaming: true }));
    store.dispatch(startContentBlock({
      sessionId: "s1", index: 0, blockType: "tool_call", id: "tu_1", name: "cmd", display_name: "Command", startedAt: t0,
    }));
    store.dispatch(appendContentDelta({
      sessionId: "s1", index: 0, partialJson: serialized.slice(0, -1), receivedAt: t0 + 100,
    }));

    renderStreaming(store);
    const pre = screen.getByTestId("trace-card").querySelector("pre")!;
    expect(pre.textContent).not.toContain("END_MARKER");
    expect(pre.textContent).toContain("…");

    act(() => {
      store.dispatch(appendContentDelta({
        sessionId: "s1", index: 0, partialJson: serialized.slice(-1), receivedAt: t0 + 200,
      }));
    });
    expect(pre.textContent).toContain("END_MARKER");
    expect(pre.textContent).not.toContain("…");
    expect(screen.getByText("queued")).toBeTruthy();
  });
});
