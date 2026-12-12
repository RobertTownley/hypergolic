import { describe, it, expect } from "vitest";
import { createTestStore, makeSession } from "@/test/fixtures";
import { upsertSession } from "@/store/sessionsSlice";
import { handleWsEvent } from "@/api/wsEventHandler";
import { buildLedger } from "@/chat/Ledger/ledgerModel";

describe("watchesSlice & wsEventHandler integration", () => {
  it("handles event_message, session_watches_updated, and session_events_updated", () => {
    const store = createTestStore();
    store.dispatch(upsertSession(makeSession({ id: "s1", status: "idle", updated_at: "2024-01-01T00:00:00Z" })));
    store.dispatch(upsertSession(makeSession({ id: "s2", status: "idle", updated_at: "2024-01-02T00:00:00Z" })));

    handleWsEvent(store.dispatch, {
      type: "session_watches_updated",
      session_id: "s1",
      role: "system",
      content: [{
        active_count: 1,
        watches: [{
          id: "w1",
          session_id: "s1",
          watcher_id: "gh_pr",
          watcher_name: "GitHub PR",
          watch_key: "#482",
          params: { pr: 482 },
          status: "active",
          next_check_at: "2025-01-01T00:01:00Z",
          last_checked_at: null,
          consecutive_errors: 0,
          last_error: null,
          created_at: "2025-01-01T00:00:00Z",
        }],
      }],
    });
    expect(store.getState().watches.watchesBySessionId["s1"]).toHaveLength(1);
    expect(store.getState().sessions.entities["s1"]?.active_watch_count).toBe(1);

    handleWsEvent(store.dispatch, {
      type: "session_events_updated",
      session_id: "s1",
      role: "system",
      content: [{
        staged_count: 1,
        queued_count: 0,
        events: [{
          id: "ev1",
          session_id: "s1",
          watcher_id: "gh_pr",
          watcher_name: "GitHub PR",
          watch_key: "#482",
          kind: "copilot_review",
          title: "Copilot reviewed PR #482",
          body: "Inline comment",
          data: null,
          status: "staged",
          created_at: "2025-01-01T00:00:30Z",
        }],
      }],
    });
    expect(store.getState().watches.stagedEventsBySessionId["s1"]).toHaveLength(1);
    expect(store.getState().sessions.entities["s1"]?.staged_event_count).toBe(1);
    expect(store.getState().sessions.ids[0]).toBe("s1");

    const wsEv = {
      type: "event_message" as const,
      role: "event" as const,
      session_id: "s1",
      message_id: "m-ev-1",
      content: [{
        type: "text",
        text: "<event>Inline comment</event>",
        meta: {
          watcher_id: "gh_pr",
          watcher_name: "GitHub PR",
          watch_key: "#482",
          kind: "copilot_review",
          title: "Copilot reviewed PR #482",
          body: "Inline comment",
        },
      }],
    };
    handleWsEvent(store.dispatch, wsEv);
    handleWsEvent(store.dispatch, wsEv);
    const msgs = store.getState().messages.bySessionId["s1"] ?? [];
    expect(msgs).toHaveLength(1);
    const ledger = buildLedger(msgs);
    expect(ledger).toHaveLength(1);
    expect(ledger[0]?.kind).toBe("event");
  });
});
