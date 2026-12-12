import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { Provider } from "react-redux";
import { MergeReviewTakeover } from "./MergeReviewTakeover";
import {
  loadMessages,
  setSessionError,
  startContentBlock,
  type PendingApproval,
} from "@/store/messagesSlice";
import { upsertSession } from "@/store/sessionsSlice";
import { clearReviewState, loadReviewThreads, upsertReviewThread } from "@/store/reviewSlice";
import { createTestStore, makeSession } from "@/test/fixtures";
import type { ReviewThread } from "@/api/reviewQuestions";
import type { GitReviewResponse } from "@/types/api";

const sendApprovalResponse = vi.fn();
vi.mock("@/api/WebSocketProvider", () => ({
  useWebSocket: () => ({ sendApprovalResponse, sendRaw: () => Promise.resolve() }),
}));

const REVIEW: GitReviewResponse = {
  session_id: "s1",
  branch: "feat",
  base_branch: "main",
  merge_base: "abc",
  ahead: 2,
  behind: 0,
  commits: [
    { hash: "h1", short_hash: "h1", author: "a", date: "d", message: "first", refs: "" },
  ],
  files: [
    {
      path: "a.py",
      old_path: null,
      status: "M",
      additions: 1,
      deletions: 1,
      patch: "@@ -1,2 +1,2 @@\n context\n-old\n+new\n",
    },
    {
      path: "src/nested/b.py",
      old_path: null,
      status: "A",
      additions: 3,
      deletions: 0,
      patch: "@@ -0,0 +1,3 @@\n+x\n+y\n+z\n",
    },
  ],
};

const fetchGitReview = vi.fn(() => Promise.resolve(REVIEW));
vi.mock("@/api/git", () => ({
  fetchGitReview: (...args: unknown[]) => fetchGitReview(...(args as [])),
}));

const fetchReviewThreads = vi.fn<() => Promise<ReviewThread[]>>(() => Promise.resolve([]));
const askReviewQuestion = vi.fn();
const askFollowupQuestion = vi.fn();
const addReviewThreadComment = vi.fn();
const removeReviewThreadComment = vi.fn();

vi.mock("@/api/reviewQuestions", () => ({
  fetchReviewThreads: (...args: unknown[]) => fetchReviewThreads(...(args as [])),
  askReviewQuestion: (...args: unknown[]) => askReviewQuestion(...(args as [])),
  askFollowupQuestion: (...args: unknown[]) => askFollowupQuestion(...(args as [])),
  addReviewThreadComment: (...args: unknown[]) => addReviewThreadComment(...(args as [])),
  removeReviewThreadComment: (...args: unknown[]) => removeReviewThreadComment(...(args as [])),
}));

function makeApproval(): PendingApproval {
  return {
    toolUseId: "tu1",
    toolName: "Merge",
    toolId: "land",
    toolInput: { repo: "app", commit_message: "Do the thing\n\nBecause of reasons." },
    sessionId: "s1",
  };
}

function renderTakeover(approval: PendingApproval | null = makeApproval()) {
  const store = createTestStore();
  return {
    store,
    ...render(
      <Provider store={store}>
        <MergeReviewTakeover sessionId="s1" approval={approval} />
      </Provider>
    ),
  };
}

beforeEach(() => {
  sendApprovalResponse.mockClear();
  fetchReviewThreads.mockReset();
  fetchReviewThreads.mockResolvedValue([]);
  askReviewQuestion.mockReset();
  askFollowupQuestion.mockReset();
  addReviewThreadComment.mockReset();
  removeReviewThreadComment.mockReset();
});

describe("MergeReviewTakeover", () => {
  it("renders branches, files, and diff after loading", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    expect(screen.getByText("main")).toBeTruthy();
    // Default selection follows the rail's visual (tree) order: dirs first
    expect(screen.getByText("x")).toBeTruthy();
    fireEvent.click(screen.getByText("a.py"));
    expect(screen.getByText("new")).toBeTruthy();
    expect(screen.getByText("Approve merge")).toBeTruthy();
  });

  it("shows the agent's description as markdown and collapses it", async () => {
    const approval = makeApproval();
    approval.toolInput.description = "## Why\n\nFixes **the bug**.";
    renderTakeover(approval);
    await waitFor(() => expect(screen.getByText("the bug")).toBeTruthy());
    expect(screen.getByRole("heading", { name: "Why" })).toBeTruthy();
    fireEvent.click(screen.getByText("Hide description"));
    expect(screen.queryByText("the bug")).toBeNull();
    expect(screen.getByText("Why")).toBeTruthy();
  });

  it("reviews the land target branch named by the approval", async () => {
    const approval = makeApproval();
    approval.toolInput.arguments = {
      sha: "a".repeat(40), base_sha: "b".repeat(40), branch: "ABC-1204",
    };
    renderTakeover(approval);
    await waitFor(() => expect(screen.getByText("Merge into ABC-1204")).toBeTruthy());
    expect(fetchGitReview).toHaveBeenCalledWith(
      { sessionId: "s1", repoScope: "app" },
      { head: "a".repeat(40), base: "b".repeat(40), branch: "ABC-1204", view: "merge" },
    );
  });

  it("explains a clean merge candidate and toggles to the full range", async () => {
    const clean: GitReviewResponse = {
      ...REVIEW, files: [],
      merge: { parents: ["p1", "p2"], merged_from: "main", merged_count: 26, conflict_paths: [], view: "merge" },
    };
    fetchGitReview.mockResolvedValueOnce(clean);
    fetchGitReview.mockResolvedValueOnce({ ...REVIEW, merge: { ...clean.merge!, view: "range" } });
    const approval = makeApproval();
    approval.toolInput.arguments = { sha: "a".repeat(40), base_sha: "b".repeat(40), branch: "pr" };
    renderTakeover(approval);
    await waitFor(() =>
      expect(screen.getByText("Clean merge of 26 commits from main; no conflict resolutions")).toBeTruthy(),
    );
    expect(screen.getByText("No conflict resolutions to review")).toBeTruthy();
    fireEvent.click(screen.getByText("Show full range diff"));
    await waitFor(() => expect(screen.getByText("a.py")).toBeTruthy());
    expect(fetchGitReview).toHaveBeenLastCalledWith(
      { sessionId: "s1", repoScope: "app" },
      { head: "a".repeat(40), base: "b".repeat(40), branch: "pr", view: "range" },
    );
    expect(screen.getByText("Show conflict resolutions only")).toBeTruthy();
  });

  it("renders changed files as a directory tree", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    expect(screen.getByText("src")).toBeTruthy();
    expect(screen.getByText("nested")).toBeTruthy();
    expect(screen.getByText("b.py")).toBeTruthy();
    fireEvent.click(screen.getByText("src"));
    expect(screen.queryByText("b.py")).toBeNull();
  });

  it("expands the commit body when there is no description", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    expect(screen.getByText("Squash commit")).toBeTruthy();
    expect(screen.getByText("Do the thing")).toBeTruthy();
    expect(screen.getByText("Because of reasons.")).toBeTruthy();
    expect(screen.queryByText("No description provided")).toBeNull();
    fireEvent.click(screen.getByText("Hide full message"));
    expect(screen.queryByText("Because of reasons.")).toBeNull();
  });

  it("collapses the commit body behind a description", async () => {
    const approval = makeApproval();
    approval.toolInput.description = "Fixes the bug.";
    renderTakeover(approval);
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    expect(screen.queryByText("Because of reasons.")).toBeNull();
    fireEvent.click(screen.getByText("Show full message"));
    expect(screen.getByText("Because of reasons.")).toBeTruthy();
  });

  it("flags a land with neither description nor body", async () => {
    const approval = makeApproval();
    approval.toolInput.commit_message = "Do the thing";
    approval.toolInput.mode = "fast-forward";
    renderTakeover(approval);
    await waitFor(() => expect(screen.getByText("No description provided")).toBeTruthy());
    expect(screen.getByText("Fast-forward")).toBeTruthy();
  });

  it("hides the action bar in ambient mode", async () => {
    renderTakeover(null);
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    expect(screen.queryByText("Approve merge")).toBeNull();
    expect(screen.getByText("Reviewing vs base")).toBeTruthy();
  });

  it("approve sends an approval response", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("Approve merge")).toBeTruthy());
    fireEvent.click(screen.getByText("Approve merge"));
    await waitFor(() =>
      expect(sendApprovalResponse).toHaveBeenCalledWith("s1", "tu1", true, undefined, undefined)
    );
  });

  it("queues an inline comment and sends it on request changes", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("a.py")).toBeTruthy());
    fireEvent.click(screen.getByText("a.py"));
    fireEvent.click(screen.getByText("new"));
    const textarea = await screen.findByPlaceholderText("Comment for the agent…");
    fireEvent.change(textarea, { target: { value: "why?" } });
    fireEvent.click(screen.getByText("Add comment"));
    expect(screen.getByText("1 inline comment queued")).toBeTruthy();

    fireEvent.click(screen.getByText("Request changes"));
    await waitFor(() => expect(sendApprovalResponse).toHaveBeenCalled());
    const [sid, tuid, approved, reason, annotations] = sendApprovalResponse.mock.calls[0];
    expect([sid, tuid, approved]).toEqual(["s1", "tu1", false]);
    expect(reason).toBe("See inline review comments.");
    expect(annotations).toHaveLength(1);
    expect(annotations[0].highlighted_text).toBe("a.py:2");
    expect(annotations[0].comment).toBe("why?");
  });

  it("close dismisses the pending approval", async () => {
    const { store } = renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    fireEvent.click(screen.getByText("Back to session"));
    expect(store.getState().review.bySession["s1"].dismissedToolUseIds).toEqual({ tu1: true });
  });

  it("marking viewed with 'v' advances to the next file", async () => {
    const { store } = renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    // Default selection is the first file in tree order (src/nested/b.py)
    fireEvent.keyDown(window, { key: "v" });
    const state = store.getState().review.bySession["s1"];
    expect(state.viewed["src/nested/b.py"]).toBe(true);
    expect(state.selectedPath).toBe("a.py");
  });

  it("arrow keys scroll the diff area", async () => {
    renderTakeover();
    await waitFor(() => expect(screen.getByText("feat")).toBeTruthy());
    const diffArea = document.querySelector('[class*="diffArea"]') as HTMLElement;
    const scrollBy = vi.fn();
    diffArea.scrollBy = scrollBy;
    fireEvent.keyDown(window, { key: "ArrowDown" });
    expect(scrollBy).toHaveBeenCalledWith({ top: 120 });
    fireEvent.keyDown(window, { key: "ArrowUp" });
    expect(scrollBy).toHaveBeenCalledWith({ top: -120 });
  });

  it("asks an inline question, displays the agent response, and supports follow-up comments", async () => {
    askReviewQuestion.mockResolvedValueOnce({
      id: "t1",
      request_id: "tu1",
      child_session_id: "child-1",
      path: "a.py",
      line: 2,
      side: "new",
      items: [
        { id: "q1", kind: "question", text: "Would the linter fail here?", created_at: "2026-01-01T00:00:00Z" },
        { id: "a1", kind: "answer", text: "I ran `ruff check` and **it passed**.", created_at: "2026-01-01T00:00:01Z" },
      ],
    });
    addReviewThreadComment.mockResolvedValueOnce({
      id: "t1",
      request_id: "tu1",
      child_session_id: "child-1",
      path: "a.py",
      line: 2,
      side: "new",
      items: [
        { id: "q1", kind: "question", text: "Would the linter fail here?", created_at: "2026-01-01T00:00:00Z" },
        { id: "a1", kind: "answer", text: "I ran `ruff check` and **it passed**.", created_at: "2026-01-01T00:00:01Z" },
        { id: "c1", kind: "comment", text: "Okay yeah please also add a test", created_at: "2026-01-01T00:00:02Z" },
      ],
    });

    renderTakeover();
    await waitFor(() => expect(screen.getByText("a.py")).toBeTruthy());
    fireEvent.click(screen.getByText("a.py"));
    fireEvent.click(screen.getByText("new"));

    const textarea = await screen.findByPlaceholderText("Comment for the agent…");
    fireEvent.change(textarea, { target: { value: "Would the linter fail here?" } });
    const inlineAskButtons = screen.getAllByRole("button", { name: "Ask" });
    fireEvent.click(inlineAskButtons[0]);

    await waitFor(() => expect(askReviewQuestion).toHaveBeenCalledTimes(1));
    expect(askReviewQuestion.mock.calls[0][0]).toBe("s1");
    expect(askReviewQuestion.mock.calls[0][1]).toMatchObject({
      request_id: "tu1",
      question: "Would the linter fail here?",
      path: "a.py",
      line: 2,
      side: "new",
    });

    expect(await screen.findByText("it passed")).toBeTruthy();
    expect(screen.getByText("1 Q&A thread")).toBeTruthy();

    fireEvent.click(screen.getByText("Reply or add comment…"));
    const replyBox = await screen.findByPlaceholderText("Ask a follow-up or leave a review comment…");
    fireEvent.change(replyBox, { target: { value: "Okay yeah please also add a test" } });
    fireEvent.click(screen.getByRole("button", { name: "Add comment" }));

    await waitFor(() => expect(addReviewThreadComment).toHaveBeenCalledWith(
      "s1",
      "t1",
      "Okay yeah please also add a test",
    ));
    expect(await screen.findByText("Queued comment")).toBeTruthy();
    expect(screen.getByText("1 inline comment queued")).toBeTruthy();
  });

  it("asks a general review question from the bottom action bar", async () => {
    askReviewQuestion.mockResolvedValueOnce({
      id: "t-general",
      request_id: "tu1",
      child_session_id: "child-2",
      path: null,
      line: null,
      side: null,
      items: [
        { id: "q1", kind: "question", text: "Are migrations reversible?", created_at: "2026-01-01T00:00:00Z" },
      ],
    });

    renderTakeover();
    await waitFor(() => expect(screen.getByText("Approve merge")).toBeTruthy());
    const overallInput = screen.getByPlaceholderText("Overall feedback or question (optional)…");
    fireEvent.change(overallInput, { target: { value: "Are migrations reversible?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => expect(askReviewQuestion).toHaveBeenCalledWith("s1", {
      request_id: "tu1",
      question: "Are migrations reversible?",
      path: null,
      line: null,
      side: null,
      diff_context: null,
    }));
    expect(await screen.findByText("General question")).toBeTruthy();
    expect(screen.getByText("Are migrations reversible?")).toBeTruthy();
  });

  it("preserves overall feedback draft when asking a general question fails", async () => {
    askReviewQuestion.mockRejectedValueOnce(new Error("Broker unavailable"));
    renderTakeover();
    await waitFor(() => expect(screen.getByText("Approve merge")).toBeTruthy());
    const overallInput = screen.getByPlaceholderText(
      "Overall feedback or question (optional)…",
    ) as HTMLInputElement;
    fireEvent.change(overallInput, { target: { value: "Keep this question" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText("Broker unavailable")).toBeTruthy();
    expect(overallInput.value).toBe("Keep this question");
  });

  it("does not mistake bridge or prior answers for a pending question and stops Thinking on terminal child status", async () => {
    const pendingThread = {
      id: "t-remount",
      request_id: "tu1",
      child_session_id: "child-remount",
      path: "a.py",
      line: 2,
      side: "new" as const,
      items: [
        { id: "q-prev", kind: "question" as const, text: "First question?", created_at: "2026-01-01T00:00:01Z" },
        { id: "a-prev", kind: "answer" as const, text: "Previous answer text", created_at: "2026-01-01T00:00:02Z" },
        { id: "q-pending", kind: "question" as const, text: "Second pending question?", created_at: "2026-01-01T00:00:10Z" },
      ],
    };
    fetchReviewThreads.mockResolvedValue([pendingThread]);

    const { store } = renderTakeover();
    store.dispatch(upsertReviewThread({
      sessionId: "s1",
      thread: {
        id: "t-stale",
        request_id: "other-req",
        child_session_id: "child-stale",
        path: null,
        line: null,
        side: null,
        items: [{ id: "qs", kind: "question", text: "Stale request question", created_at: "2026-01-01T00:00:00Z" }],
      },
    }));
    store.dispatch(
      upsertSession(makeSession({ id: "child-remount", status: "error", parent_id: "s1" })),
    );
    store.dispatch({
      type: loadMessages.fulfilled.type,
      payload: {
        sessionId: "child-remount",
        fetchedAt: "2026-01-01T00:00:12Z",
        messages: [
          {
            id: "bridge-ack",
            role: "assistant",
            session_id: "child-remount",
            created_at: "2026-01-01T00:00:00Z",
            content: [{ type: "text", text: "Understood — ready to answer questions about the merge candidate." }],
          },
          {
            id: "q-prev",
            role: "user",
            session_id: "child-remount",
            created_at: "2026-01-01T00:00:01Z",
            content: [{ type: "text", text: "First question?" }],
          },
          {
            id: "a-prev",
            role: "assistant",
            session_id: "child-remount",
            created_at: "2026-01-01T00:00:02Z",
            content: [{ type: "text", text: "Previous answer text" }],
          },
          {
            id: "q-pending",
            role: "user",
            session_id: "child-remount",
            created_at: "2026-01-01T00:00:10Z",
            content: [{ type: "text", text: "Second pending question?" }],
          },
        ],
      },
    });

    await waitFor(() => expect(screen.getByText("a.py")).toBeTruthy());
    fireEvent.click(screen.getByText("a.py"));
    expect(await screen.findByText("Second pending question?")).toBeTruthy();

    fireEvent.click(screen.getByText("Split"));
    fireEvent.click(screen.getByText("Unified"));

    expect(screen.queryByText("Understood — ready to answer questions about the merge candidate.")).toBeNull();
    expect(screen.getAllByText("Previous answer text")).toHaveLength(1);
    expect(screen.queryByText("Thinking…")).toBeNull();
    expect(screen.getByText("Agent failed to answer this question.")).toBeTruthy();
    expect(screen.queryByText("Stale request question")).toBeNull();

    store.dispatch(
      startContentBlock({
        sessionId: "child-remount",
        index: 0,
        blockType: "tool_call",
        id: "tc1",
        name: "cmd",
      }),
    );
    expect(await screen.findByText("Running command in candidate sandbox…")).toBeTruthy();
  });

  it("does not clobber newer thread mutations or resurrect cleared state on stale loadReviewThreads", async () => {
    let resolveFetch!: (val: ReviewThread[]) => void;
    fetchReviewThreads.mockImplementationOnce(
      () => new Promise<ReviewThread[]>((r) => { resolveFetch = r; }),
    );
    const store = createTestStore();
    const loadPromise = store.dispatch(loadReviewThreads({ sessionId: "s1", requestId: "tu1" }));

    store.dispatch(upsertReviewThread({
      sessionId: "s1",
      thread: {
        id: "t1",
        request_id: "tu1",
        child_session_id: "c1",
        path: null,
        line: null,
        side: null,
        items: [
          { id: "q1", kind: "question", text: "q", created_at: "2026-01-01T00:00:00Z" },
          { id: "cm1", kind: "comment", text: "newer comment", created_at: "2026-01-01T00:00:05Z" },
        ],
      },
    }));

    resolveFetch([
      {
        id: "t1",
        request_id: "tu1",
        child_session_id: "c1",
        path: null,
        line: null,
        side: null,
        items: [{ id: "q1", kind: "question", text: "q", created_at: "2026-01-01T00:00:00Z" }],
      },
    ]);
    await loadPromise;

    expect(store.getState().review.bySession.s1?.threads[0].items).toHaveLength(2);

    let resolveSecond!: (val: ReviewThread[]) => void;
    fetchReviewThreads.mockImplementationOnce(
      () => new Promise<ReviewThread[]>((r) => { resolveSecond = r; }),
    );
    const secondPromise = store.dispatch(loadReviewThreads({ sessionId: "s1", requestId: "tu1" }));
    store.dispatch(clearReviewState({ sessionId: "s1" }));
    resolveSecond([
      {
        id: "t1",
        request_id: "tu1",
        child_session_id: "c1",
        path: null,
        line: null,
        side: null,
        items: [{ id: "q1", kind: "question", text: "q", created_at: "2026-01-01T00:00:00Z" }],
      },
    ]);
    await secondPromise;
    expect(store.getState().review.bySession.s1).toBeUndefined();
  });

  it("retains error banner after loadMessages clears errorBySessionId and ignores non-answer assistant messages", async () => {
    const erroredThread: ReviewThread = {
      id: "t-err",
      request_id: "tu1",
      child_session_id: "child-err",
      path: null,
      line: null,
      side: null,
      items: [
        { id: "q-err", kind: "question", text: "Will this crash?", created_at: "2026-01-01T00:00:01Z" },
      ],
    };
    const interruptedThread: ReviewThread = {
      id: "t-int",
      request_id: "tu1",
      child_session_id: "child-int",
      path: null,
      line: null,
      side: null,
      items: [
        { id: "q-int", kind: "question", text: "Still running?", created_at: "2026-01-01T00:00:01Z" },
      ],
    };
    fetchReviewThreads.mockResolvedValue([erroredThread, interruptedThread]);

    const { store } = renderTakeover();
    await waitFor(() => expect(screen.getByText("Will this crash?")).toBeTruthy());
    fetchReviewThreads.mockClear();

    store.dispatch(
      upsertSession(makeSession({ id: "child-err", status: "error", parent_id: "s1" })),
    );
    store.dispatch(
      setSessionError({
        sessionId: "child-err",
        error: "AI provider error (HTTP 500): overloaded",
      }),
    );
    store.dispatch({
      type: loadMessages.fulfilled.type,
      payload: {
        sessionId: "child-err",
        fetchedAt: "2026-01-01T00:00:05Z",
        messages: [
          {
            id: "q-err",
            role: "user",
            session_id: "child-err",
            created_at: "2026-01-01T00:00:01Z",
            content: [{ type: "text", text: "Will this crash?" }],
          },
          {
            id: "sum-1",
            role: "assistant",
            session_id: "child-err",
            stop_reason: "end_turn",
            truncated: true,
            created_at: "2026-01-01T00:00:02Z",
            content: [{ type: "text", text: "Hidden truncation summary" }],
          },
          {
            id: "sum-user-1",
            role: "user",
            session_id: "child-err",
            created_at: "2026-01-01T00:00:02Z",
            content: [{ type: "text", text: "[Conversation Summary]\n\nHidden truncation summary" }],
          },
          {
            id: "tool-preamble-1",
            role: "assistant",
            session_id: "child-err",
            stop_reason: "tool_use",
            created_at: "2026-01-01T00:00:03Z",
            content: [{ type: "text", text: "Let me run pytest first" }],
          },
          {
            id: "err-msg-1",
            role: "assistant",
            session_id: "child-err",
            stop_reason: "error",
            created_at: "2026-01-01T00:00:04Z",
            content: [{ type: "text", text: "AI provider error (HTTP 500): overloaded" }],
          },
        ],
      },
    });

    store.dispatch(
      upsertSession(makeSession({ id: "child-int", status: "idle", parent_id: "s1" })),
    );
    store.dispatch({
      type: loadMessages.fulfilled.type,
      payload: {
        sessionId: "child-int",
        fetchedAt: "2026-01-01T00:00:05Z",
        messages: [
          {
            id: "q-int",
            role: "user",
            session_id: "child-int",
            created_at: "2026-01-01T00:00:01Z",
            content: [{ type: "text", text: "Still running?" }],
          },
          {
            id: "int-msg-1",
            role: "assistant",
            session_id: "child-int",
            stop_reason: "interrupted",
            created_at: "2026-01-01T00:00:03Z",
            content: [{ type: "text", text: "Partial reply\n\n---\n*[Response interrupted by user]*" }],
          },
        ],
      },
    });

    expect(store.getState().messages.errorBySessionId["child-err"]).toBeUndefined();
    expect(await screen.findByText("AI provider error (HTTP 500): overloaded")).toBeTruthy();
    expect(screen.getAllByText("AI provider error (HTTP 500): overloaded")).toHaveLength(1);
    expect(screen.queryByText("Hidden truncation summary")).toBeNull();
    expect(screen.queryByText("Let me run pytest first")).toBeNull();
    expect(screen.queryByText(/Partial reply/)).toBeNull();
    expect(screen.getByText("Question was interrupted.")).toBeTruthy();
    expect(fetchReviewThreads).not.toHaveBeenCalled();
  });
});
