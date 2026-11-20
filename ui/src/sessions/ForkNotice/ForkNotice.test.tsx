import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { Provider } from "react-redux";
import { ForkNotice, FORK_NOTICE_MS } from "./ForkNotice";
import { showForkNotice } from "@/store/uiSlice";
import { setActiveSession } from "@/store/sessionsSlice";
import { createTestStore } from "@/test/fixtures";

function setup() {
  const store = createTestStore();
  store.dispatch(setActiveSession("abc12345-source"));
  store.dispatch(showForkNotice({ sourceId: "abc12345-source", forkedId: "def45678-fork" }));
  render(
    <Provider store={store}>
      <ForkNotice />
    </Provider>,
  );
  return store;
}

describe("ForkNotice", () => {
  afterEach(() => vi.useRealTimers());

  it("names both sessions", () => {
    setup();
    expect(screen.getByText("Session abc12345 Forked")).toBeInTheDocument();
    expect(screen.getByText("New Session ID: def45678")).toBeInTheDocument();
  });

  it("opens the fork on click and goes away", () => {
    const store = setup();
    fireEvent.click(screen.getByRole("button"));
    expect(store.getState().sessions.activeSessionId).toBe("def45678-fork");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("dismisses itself without leaving the current session", () => {
    vi.useFakeTimers();
    const store = setup();
    act(() => vi.advanceTimersByTime(FORK_NOTICE_MS));
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(store.getState().sessions.activeSessionId).toBe("abc12345-source");
  });

  it("times out a later notice after an earlier one was clicked", () => {
    vi.useFakeTimers();
    const store = setup();
    const button = screen.getByRole("button");
    fireEvent.mouseEnter(button);
    fireEvent.click(button);
    act(() => {
      store.dispatch(showForkNotice({ sourceId: "def45678-fork", forkedId: "ghi78901-fork" }));
    });
    expect(screen.getByText("New Session ID: ghi78901")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(FORK_NOTICE_MS));
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("stays while focused", () => {
    vi.useFakeTimers();
    setup();
    fireEvent.focus(screen.getByRole("button"));
    act(() => vi.advanceTimersByTime(FORK_NOTICE_MS * 2));
    expect(screen.getByRole("button")).toBeInTheDocument();
  });

  it("stays while hovered", () => {
    vi.useFakeTimers();
    setup();
    fireEvent.mouseEnter(screen.getByRole("button"));
    act(() => vi.advanceTimersByTime(FORK_NOTICE_MS * 2));
    expect(screen.getByRole("button")).toBeInTheDocument();
  });
});
