import { createAsyncThunk, createSlice, type PayloadAction } from "@reduxjs/toolkit";
import type { Annotation, GitReviewResponse, RepoScope } from "@/types/api";
import { fetchGitReview, type CandidateSpan } from "@/api/git";
import { fetchReviewThreads, type ReviewThread } from "@/api/reviewQuestions";
import { dedupeCondition } from "@/store/dedupeThunk";
import { addKeyedCases, asyncEntry, type AsyncEntry } from "@/store/asyncMap";

export interface ReviewComment {
  id: string;
  path: string;
  line: number;
  side: "old" | "new";
  text: string;
}

export type DiffMode = "unified" | "split";

interface SessionReviewState {
  manuallyOpen: boolean;
  dismissedToolUseIds: Record<string, true>;
  viewed: Record<string, boolean>;
  comments: ReviewComment[];
  threads: ReviewThread[];
  threadsMutationSeq: number;
  threadSeqById: Record<string, number>;
  loadSeqByThunkId: Record<string, number>;
  annotations: Annotation[];
  selectedPath: string | null;
  diffMode: DiffMode;
  overallNote: string;
  review: AsyncEntry<GitReviewResponse | null>;
}

interface ReviewState {
  bySession: Record<string, SessionReviewState>;
}

const initialState: ReviewState = { bySession: {} };

export function commentsToAnnotations(comments: ReviewComment[]): Annotation[] | undefined {
  if (comments.length === 0) return undefined;
  return comments.map((c, i) => ({
    id: c.id,
    highlighted_text: `${c.path}:${c.line}${c.side === "old" ? " (removed line)" : ""}`,
    comment: c.text,
    position: i,
  }));
}

function ensure(state: ReviewState, sessionId: string): SessionReviewState {
  if (!state.bySession[sessionId]) {
    state.bySession[sessionId] = {
      manuallyOpen: false,
      dismissedToolUseIds: {},
      viewed: {},
      comments: [],
      threads: [],
      threadsMutationSeq: 0,
      threadSeqById: {},
      loadSeqByThunkId: {},
      annotations: [],
      selectedPath: null,
      diffMode: "unified",
      overallNote: "",
      review: asyncEntry<GitReviewResponse | null>(null),
    };
  }
  return state.bySession[sessionId];
}

// Single source of truth for the git review fetch. Every consumer (merge
// review takeover, publish-PR commit list) dispatches this and reads the
// per-session slot; concurrent dispatches for the same session collapse to
// one request via the dedupeThunk middleware.
interface LoadGitReviewArg {
  sessionId: string;
  repoScope?: RepoScope;
  span?: CandidateSpan;
}

interface LoadReviewThreadsArg {
  sessionId: string;
  requestId: string;
}

export const loadReviewThreads = createAsyncThunk(
  "review/loadReviewThreads",
  async ({ sessionId, requestId }: LoadReviewThreadsArg) =>
    fetchReviewThreads(sessionId, requestId),
  {
    condition: dedupeCondition<LoadReviewThreadsArg>(
      "review/loadReviewThreads",
      (arg) => `${arg.sessionId}:${arg.requestId}`,
    ),
  },
);

export const loadGitReview = createAsyncThunk(
  "review/loadGitReview",
  async ({ sessionId, repoScope, span }: LoadGitReviewArg) =>
    fetchGitReview({ sessionId, repoScope }, span),
  {
    condition: dedupeCondition<LoadGitReviewArg>(
      "review/loadGitReview",
      (arg) =>
        `${arg.sessionId}:${arg.repoScope ?? "app"}:${arg.span ? `${arg.span.base}..${arg.span.head}@${arg.span.branch ?? ""}#${arg.span.view ?? ""}` : ""}`,
    ),
  },
);

const reviewSlice = createSlice({
  name: "review",
  initialState,
  reducers: {
    openReview(state, action: PayloadAction<{ sessionId: string; toolUseId?: string }>) {
      const s = ensure(state, action.payload.sessionId);
      s.manuallyOpen = true;
      if (action.payload.toolUseId) {
        delete s.dismissedToolUseIds[action.payload.toolUseId];
      }
    },
    closeReview(state, action: PayloadAction<{ sessionId: string; toolUseId?: string }>) {
      const s = ensure(state, action.payload.sessionId);
      s.manuallyOpen = false;
      if (action.payload.toolUseId) {
        s.dismissedToolUseIds[action.payload.toolUseId] = true;
      }
    },
    toggleViewed(state, action: PayloadAction<{ sessionId: string; path: string }>) {
      const s = ensure(state, action.payload.sessionId);
      s.viewed[action.payload.path] = !s.viewed[action.payload.path];
    },
    selectReviewFile(state, action: PayloadAction<{ sessionId: string; path: string | null }>) {
      ensure(state, action.payload.sessionId).selectedPath = action.payload.path;
    },
    setDiffMode(state, action: PayloadAction<{ sessionId: string; mode: DiffMode }>) {
      ensure(state, action.payload.sessionId).diffMode = action.payload.mode;
    },
    addComment(state, action: PayloadAction<{ sessionId: string; comment: ReviewComment }>) {
      ensure(state, action.payload.sessionId).comments.push(action.payload.comment);
    },
    removeComment(state, action: PayloadAction<{ sessionId: string; commentId: string }>) {
      const s = ensure(state, action.payload.sessionId);
      s.comments = s.comments.filter((c) => c.id !== action.payload.commentId);
    },
    setOverallNote(state, action: PayloadAction<{ sessionId: string; note: string }>) {
      ensure(state, action.payload.sessionId).overallNote = action.payload.note;
    },
    upsertReviewThread(state, action: PayloadAction<{ sessionId: string; thread: ReviewThread }>) {
      const s = ensure(state, action.payload.sessionId);
      s.threadsMutationSeq += 1;
      s.threadSeqById[action.payload.thread.id] = s.threadsMutationSeq;
      const idx = s.threads.findIndex((t) => t.id === action.payload.thread.id);
      if (idx >= 0) {
        s.threads[idx] = action.payload.thread;
      } else {
        s.threads.push(action.payload.thread);
      }
    },
    addAnnotation(state, action: PayloadAction<{ sessionId: string; annotation: Annotation }>) {
      ensure(state, action.payload.sessionId).annotations.push(action.payload.annotation);
    },
    removeAnnotation(state, action: PayloadAction<{ sessionId: string; annotationId: string }>) {
      const s = ensure(state, action.payload.sessionId);
      s.annotations = s.annotations.filter((a) => a.id !== action.payload.annotationId);
    },
    clearAnnotations(state, action: PayloadAction<{ sessionId: string }>) {
      const s = state.bySession[action.payload.sessionId];
      if (s) s.annotations = [];
    },
    clearReviewState(state, action: PayloadAction<{ sessionId: string }>) {
      delete state.bySession[action.payload.sessionId];
    },
  },
  extraReducers: (builder) => {
    addKeyedCases(builder, loadGitReview, {
      entry: (s: ReviewState, k) => ensure(s, k).review,
      key: (arg) => arg.sessionId,
      data: (payload) => payload,
      failMessage: "Failed to fetch review",
    });
    builder
      .addCase(loadReviewThreads.pending, (state, action) => {
        const s = ensure(state, action.meta.arg.sessionId);
        s.loadSeqByThunkId[action.meta.requestId] = s.threadsMutationSeq;
      })
      .addCase(loadReviewThreads.fulfilled, (state, action) => {
        const s = state.bySession[action.meta.arg.sessionId];
        if (!s) return;
        const startedSeq = s.loadSeqByThunkId[action.meta.requestId];
        delete s.loadSeqByThunkId[action.meta.requestId];
        if (startedSeq === undefined) return;

        const targetReq = action.meta.arg.requestId;
        const otherReqThreads = s.threads.filter((t) => t.request_id !== targetReq);
        const existingById = new Map(
          s.threads.filter((t) => t.request_id === targetReq).map((t) => [t.id, t]),
        );
        const merged: ReviewThread[] = [];
        const seenIds = new Set<string>();
        for (const incoming of action.payload) {
          seenIds.add(incoming.id);
          const localSeq = s.threadSeqById[incoming.id] ?? 0;
          const existing = existingById.get(incoming.id);
          merged.push(existing && localSeq > startedSeq ? existing : incoming);
        }
        for (const [id, existing] of existingById) {
          if (!seenIds.has(id) && (s.threadSeqById[id] ?? 0) > startedSeq) {
            merged.push(existing);
          }
        }
        s.threads = [...otherReqThreads, ...merged];
      })
      .addCase(loadReviewThreads.rejected, (state, action) => {
        const s = state.bySession[action.meta.arg.sessionId];
        if (s) delete s.loadSeqByThunkId[action.meta.requestId];
      });
  },
});

export const {
  openReview,
  closeReview,
  toggleViewed,
  selectReviewFile,
  setDiffMode,
  addComment,
  removeComment,
  setOverallNote,
  upsertReviewThread,
  addAnnotation,
  removeAnnotation,
  clearAnnotations,
  clearReviewState,
} = reviewSlice.actions;

export default reviewSlice.reducer;
