import { createAsyncThunk, createSlice, type PayloadAction } from "@reduxjs/toolkit";
import type { SessionEventInfo, SessionWatchInfo } from "@/types/api";
import * as api from "@/api/sessions";
import { loadSessions, removeSession, updateSessionWatchCounts } from "@/store/sessionsSlice";

interface WatchesState {
  watchesBySessionId: Record<string, SessionWatchInfo[]>;
  stagedEventsBySessionId: Record<string, SessionEventInfo[]>;
  loadedBySessionId: Record<string, boolean>;
}

const initialState: WatchesState = {
  watchesBySessionId: {},
  stagedEventsBySessionId: {},
  loadedBySessionId: {},
};

const EMPTY_WATCHES: SessionWatchInfo[] = [];
const EMPTY_EVENTS: SessionEventInfo[] = [];

export const loadSessionWatches = createAsyncThunk(
  "watches/load",
  async (sessionId: string, { dispatch }) => {
    const state = await api.fetchSessionWatches(sessionId);
    dispatch(updateSessionWatchCounts({
      sessionId,
      activeWatches: state.watches.length,
      stagedEvents: state.events.length,
    }));
    return { sessionId, watches: state.watches, events: state.events };
  },
);

const watchesSlice = createSlice({
  name: "watches",
  initialState,
  reducers: {
    setSessionWatches(
      state,
      action: PayloadAction<{ sessionId: string; watches: SessionWatchInfo[] }>,
    ) {
      const { sessionId, watches } = action.payload;
      state.watchesBySessionId[sessionId] = watches;
      state.loadedBySessionId[sessionId] = true;
    },
    setSessionStagedEvents(
      state,
      action: PayloadAction<{ sessionId: string; events: SessionEventInfo[] }>,
    ) {
      const { sessionId, events } = action.payload;
      state.stagedEventsBySessionId[sessionId] = events;
      state.loadedBySessionId[sessionId] = true;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(loadSessionWatches.fulfilled, (state, action) => {
        const { sessionId, watches, events } = action.payload;
        state.watchesBySessionId[sessionId] = watches;
        state.stagedEventsBySessionId[sessionId] = events;
        state.loadedBySessionId[sessionId] = true;
      })
      .addCase(loadSessions.fulfilled, (state, action) => {
        for (const s of action.payload) {
          if ((s.active_watch_count ?? 0) === 0) {
            delete state.watchesBySessionId[s.id];
          }
          if ((s.staged_event_count ?? 0) === 0) {
            delete state.stagedEventsBySessionId[s.id];
          }
        }
      })
      .addCase(removeSession.fulfilled, (state, action) => {
        const id = action.payload;
        delete state.watchesBySessionId[id];
        delete state.stagedEventsBySessionId[id];
        delete state.loadedBySessionId[id];
      });
  },
});

export const selectSessionWatches = (
  state: { watches: WatchesState },
  sessionId: string | null,
): SessionWatchInfo[] =>
  (sessionId ? state.watches.watchesBySessionId[sessionId] : undefined) ?? EMPTY_WATCHES;

export const selectSessionStagedEvents = (
  state: { watches: WatchesState },
  sessionId: string | null,
): SessionEventInfo[] =>
  (sessionId ? state.watches.stagedEventsBySessionId[sessionId] : undefined) ?? EMPTY_EVENTS;

export const { setSessionWatches, setSessionStagedEvents } = watchesSlice.actions;
export default watchesSlice.reducer;
