// @vitest-environment jsdom
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { Provider } from "react-redux";
import { createTestStore, makeSession } from "@/test/fixtures";
import { upsertSession } from "@/store/sessionsSlice";
import { setSessionStagedEvents, setSessionWatches } from "@/store/watchesSlice";
import { EventCard } from "./EventCard";
import { WatchesPill } from "../WatchesPill";
import { StagedEventsBanner } from "@/chat/ChatView/StagedEventsBanner";
import type { Message } from "@/types/api";

vi.mock("@/chat/MarkdownContent", () => ({
  MarkdownContent: ({ text }: { text: string }) => <div>{text}</div>,
}));

describe("EventCard, WatchesPill, and StagedEventsBanner", () => {
  it("renders EventCard metadata, body, and collapsible payload", () => {
    const message: Message = {
      id: "ev-msg-1",
      session_id: "s1",
      role: "event",
      created_at: "2025-01-01T12:00:00Z",
      content: [{
        type: "text",
        text: "<event>raw</event>",
        meta: {
          watcher_id: "gh_pr",
          watcher_name: "GitHub PR",
          watch_key: "#482",
          kind: "copilot_feedback",
          title: "Copilot left feedback on PR #482",
          body: "Please check null handling on line 44.",
          data: { threads: 2 },
        },
      }],
    };

    render(<EventCard message={message} sequence={3} />);
    expect(screen.getByText("GitHub PR")).toBeTruthy();
    expect(screen.getByText("#482")).toBeTruthy();
    expect(screen.getByText("Copilot left feedback on PR #482")).toBeTruthy();
    expect(screen.getByText("copilot_feedback")).toBeTruthy();
    expect(screen.getByText("Please check null handling on line 44.")).toBeTruthy();

    fireEvent.click(screen.getByText("Payload"));
    expect(screen.getByText(/"threads": 2/)).toBeTruthy();
  });

  it("renders WatchesPill popover and StagedEventsBanner actions", () => {
    const store = createTestStore();
    store.dispatch(upsertSession(makeSession({ id: "s1", active_watch_count: 1, staged_event_count: 1 })));
    store.dispatch(setSessionWatches({
      sessionId: "s1",
      watches: [{
        id: "w1",
        session_id: "s1",
        watcher_id: "gh_pr",
        watcher_name: "GitHub PR",
        watch_key: "#482",
        params: { pr: 482 },
        status: "active",
        next_check_at: "2025-01-01T12:01:00Z",
        last_checked_at: null,
        consecutive_errors: 0,
        last_error: null,
        created_at: "2025-01-01T12:00:00Z",
      }],
    }));
    store.dispatch(setSessionStagedEvents({
      sessionId: "s1",
      events: [{
        id: "e1",
        session_id: "s1",
        watcher_id: "gh_pr",
        watcher_name: "GitHub PR",
        watch_key: "#482",
        kind: "review",
        title: "Copilot left 3 comments on #482",
        body: "Details",
        data: null,
        status: "staged",
        created_at: "2025-01-01T12:00:30Z",
      }],
    }));

    render(
      <Provider store={store}>
        <WatchesPill sessionId="s1" />
        <StagedEventsBanner sessionId="s1" />
      </Provider>,
    );

    expect(screen.getByTestId("watches-pill").textContent).toContain("Watching#482");
    fireEvent.click(screen.getByTestId("watches-pill"));
    expect(screen.getByRole("dialog", { name: "Active watches" })).toBeTruthy();

    expect(screen.getByTestId("staged-events-banner")).toBeTruthy();
    expect(screen.getByText("Copilot left 3 comments on #482")).toBeTruthy();
    expect(screen.getByText("Wake agent")).toBeTruthy();
    expect(screen.getByText("Dismiss")).toBeTruthy();
  });
});
