import { createSlice, createAsyncThunk, type PayloadAction } from "@reduxjs/toolkit";
import type { Message, ContentBlock, UsageInfo, ResolvedApprovalView, ToolInvocation } from "@/types/api";
import * as api from "@/api/sessions";
import { removeSession } from "@/store/sessionsSlice";

interface JsonScanState {
  depth: number;
  inString: boolean;
  escape: boolean;
  started: boolean;
}

export interface StreamingBlock {
  type: string;
  text?: string;
  thinking?: string;
  id?: string;
  name?: string;
  display_name?: string;
  partialJson?: string;
  /** Epoch ms the block began streaming; a tool call's "writing" clock. */
  startedAt?: number;
  stoppedAt?: number;
  jsonScan?: JsonScanState;
}

export interface PendingApproval {
  toolUseId: string;
  toolName: string;
  toolId: string;
  toolInput: Record<string, unknown>;
  sessionId: string;
  approvalView?: ResolvedApprovalView;
  question?: { text: string; options: string[] };
}

interface MessagesState {
  bySessionId: Record<string, Message[]>;
  loadingSessionIds: Record<string, boolean>;
  loadedSessionIds: Record<string, boolean>;
  streaming: boolean;
  streamingSessions: Record<string, boolean>;
  streamingBlocksBySessionId: Record<string, StreamingBlock[]>;
  errorBySessionId: Record<string, string>;
  pendingApprovalBySession: Record<string, PendingApproval[]>;
  liveToolOutputByToolUseId: Record<string, string>;
  liveInvocationsByToolUseId: Record<string, ToolInvocation[]>;
}

function advanceJsonScan(scan: JsonScanState, chunk: string): boolean {
  for (let i = 0; i < chunk.length; i++) {
    const c = chunk[i];
    if (scan.inString) {
      if (scan.escape) {
        scan.escape = false;
      } else if (c === "\\") {
        scan.escape = true;
      } else if (c === '"') {
        scan.inString = false;
      }
      continue;
    }
    if (c === '"') {
      scan.inString = true;
    } else if (c === "{") {
      scan.started = true;
      scan.depth += 1;
    } else if (c === "}" && scan.started) {
      scan.depth -= 1;
    }
  }
  return scan.started && !scan.inString && scan.depth === 0;
}

function isCompleteJsonObject(raw: string): boolean {
  try {
    const parsed: unknown = JSON.parse(raw);
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed);
  } catch {
    return false;
  }
}

const initialState: MessagesState = {
  bySessionId: {},
  loadingSessionIds: {},
  loadedSessionIds: {},
  streaming: false,
  streamingSessions: {},
  streamingBlocksBySessionId: {},
  errorBySessionId: {},
  pendingApprovalBySession: {},
  liveToolOutputByToolUseId: {},
  liveInvocationsByToolUseId: {},
};

export const loadMessages = createAsyncThunk(
  "messages/load",
  async (sessionId: string) => {
    const fetchedAt = new Date().toISOString();
    const messages = await api.fetchMessages(sessionId);
    return { sessionId, messages, fetchedAt };
  },
  {
    condition: (sessionId, { getState }) => {
      const state = getState() as { messages: MessagesState };
      // Don't load if already loading
      if (state.messages.loadingSessionIds[sessionId]) {
        return false;
      }
      return true;
    },
  },
);

const messagesSlice = createSlice({
  name: "messages",
  initialState,
  reducers: {
    setSessionStreaming(state, action: PayloadAction<{ sessionId: string; streaming: boolean }>) {
      const { sessionId, streaming } = action.payload;
      if (streaming) {
        state.streamingSessions[sessionId] = true;
      } else {
        delete state.streamingSessions[sessionId];
      }
      state.streaming = Object.keys(state.streamingSessions).length > 0;
    },
    setSessionError(state, action: PayloadAction<{ sessionId: string; error: string | null }>) {
      const { sessionId, error } = action.payload;
      if (error) {
        state.errorBySessionId[sessionId] = error;
      } else {
        delete state.errorBySessionId[sessionId];
      }
    },
    addUserMessage(
      state,
      action: PayloadAction<{ sessionId: string; text: string; contentBlocks?: ContentBlock[] }>
    ) {
      const { sessionId, text, contentBlocks } = action.payload;
      if (!state.bySessionId[sessionId]) {
        state.bySessionId[sessionId] = [];
      }
      const content: ContentBlock[] = [
        ...(contentBlocks ?? []),
        { type: "text", text },
      ];
      state.bySessionId[sessionId].push({
        id: `user-${Date.now()}`,
        session_id: sessionId,
        role: "user",
        content,
        created_at: new Date().toISOString(),
      });
    },
    addAssistantMessage(
      state,
      action: PayloadAction<{
        sessionId: string;
        content: ContentBlock[];
        model?: string;
        stopReason?: string;
        messageId?: string;
        usage?: UsageInfo;
      }>
    ) {
      const { sessionId, content, model, stopReason, messageId, usage } = action.payload;
      if (!state.bySessionId[sessionId]) {
        state.bySessionId[sessionId] = [];
      }
      state.bySessionId[sessionId].push({
        id: messageId ?? `assistant-${Date.now()}`,
        session_id: sessionId,
        role: "assistant",
        content,
        model,
        stop_reason: stopReason,
        usage,
        created_at: new Date().toISOString(),
      });
    },
    addEventMessage(
      state,
      action: PayloadAction<{
        sessionId: string;
        content: ContentBlock[];
        messageId?: string;
      }>,
    ) {
      const { sessionId, content, messageId } = action.payload;
      if (!state.bySessionId[sessionId]) {
        state.bySessionId[sessionId] = [];
      }
      if (messageId && state.bySessionId[sessionId].some((m) => m.id === messageId)) {
        return;
      }
      state.bySessionId[sessionId].push({
        id: messageId ?? `event-${Date.now()}`,
        session_id: sessionId,
        role: "event",
        content,
        created_at: new Date().toISOString(),
      });
    },
    appendToolOutput(state, action: PayloadAction<{ toolUseId: string; text: string }>) {
      const { toolUseId, text } = action.payload;
      const prev = state.liveToolOutputByToolUseId[toolUseId] ?? "";
      state.liveToolOutputByToolUseId[toolUseId] = (prev + text).slice(-4000);
      const ids = Object.keys(state.liveToolOutputByToolUseId);
      for (const id of ids.slice(0, Math.max(0, ids.length - 32))) {
        delete state.liveToolOutputByToolUseId[id];
      }
    },
    upsertInvocation(state, action: PayloadAction<ToolInvocation>) {
      const inv = action.payload;
      const parent = inv.parent_tool_use_id;
      if (!parent) return;
      const list = state.liveInvocationsByToolUseId[parent] ?? [];
      const at = list.findIndex((i) => i.id === inv.id);
      if (at >= 0) list[at] = inv;
      else list.push(inv);
      state.liveInvocationsByToolUseId[parent] = list;
    },
    addToolResult(
      state,
      action: PayloadAction<{
        sessionId: string;
        content: ContentBlock[];
      }>
    ) {
      const { sessionId } = action.payload;
      const content = action.payload.content.map((block) => {
        const id = block.tool_use_id;
        if (!id) return block;
        delete state.liveToolOutputByToolUseId[id];
        const live = state.liveInvocationsByToolUseId[id];
        delete state.liveInvocationsByToolUseId[id];
        return live && !block.invocations ? { ...block, invocations: live } : block;
      });
      if (!state.bySessionId[sessionId]) {
        state.bySessionId[sessionId] = [];
      }
      state.bySessionId[sessionId].push({
        id: `tool-result-${Date.now()}`,
        session_id: sessionId,
        role: "user",
        content,
        created_at: new Date().toISOString(),
      });
    },
    startContentBlock(
      state,
      action: PayloadAction<{
        sessionId: string;
        index: number;
        blockType: string;
        id?: string;
        name?: string;
        display_name?: string;
        startedAt?: number;
      }>
    ) {
      const { sessionId, index, blockType, id, name, display_name, startedAt } = action.payload;
      if (!state.streamingBlocksBySessionId[sessionId]) {
        state.streamingBlocksBySessionId[sessionId] = [];
      }
      const blocks = state.streamingBlocksBySessionId[sessionId];
      const closedAt = startedAt ?? Date.now();
      for (let i = 0; i < index; i++) {
        const prev = blocks[i];
        if (prev && prev.stoppedAt === undefined) {
          prev.stoppedAt = closedAt;
          delete prev.jsonScan;
        }
      }
      blocks[index] = {
        type: blockType,
        text: blockType === "text" ? "" : undefined,
        thinking: blockType === "thinking" ? "" : undefined,
        id,
        name,
        display_name,
        startedAt,
        partialJson: blockType === "tool_call" || blockType === "tool_use" ? "" : undefined,
      };
    },
    appendContentDelta(
      state,
      action: PayloadAction<{
        sessionId: string;
        index: number;
        text?: string;
        thinking?: string;
        partialJson?: string;
        receivedAt?: number;
      }>
    ) {
      const { sessionId, index, text, thinking, partialJson, receivedAt } = action.payload;
      const blocks = state.streamingBlocksBySessionId[sessionId];
      if (!blocks) return;
      const block = blocks[index];
      if (!block) return;
      if (text !== undefined && block.text !== undefined) {
        block.text += text;
      }
      if (thinking !== undefined && block.thinking !== undefined) {
        block.thinking += thinking;
      }
      if (partialJson !== undefined && block.partialJson !== undefined) {
        block.partialJson += partialJson;
        if (block.stoppedAt === undefined && partialJson.length > 0) {
          const scan = (block.jsonScan ??= { depth: 0, inString: false, escape: false, started: false });
          if (advanceJsonScan(scan, partialJson) && isCompleteJsonObject(block.partialJson)) {
            block.stoppedAt = receivedAt ?? Date.now();
            delete block.jsonScan;
          }
        }
      }
    },
    stopContentBlock(
      state,
      action: PayloadAction<{
        sessionId: string;
        index: number;
        stoppedAt?: number;
      }>
    ) {
      const { sessionId, index, stoppedAt } = action.payload;
      const block = state.streamingBlocksBySessionId[sessionId]?.[index];
      if (!block || block.stoppedAt !== undefined) return;
      block.stoppedAt = stoppedAt ?? Date.now();
      delete block.jsonScan;
    },
    clearStreamingContent(state, action: PayloadAction<string>) {
      delete state.streamingBlocksBySessionId[action.payload];
    },
    setPendingApproval(state, action: PayloadAction<PendingApproval | null>) {
      if (action.payload) {
        const sid = action.payload.sessionId;
        if (!state.pendingApprovalBySession[sid]) {
          state.pendingApprovalBySession[sid] = [];
        }
        // The server re-sends open cards on every reconnect.
        const queue = state.pendingApprovalBySession[sid];
        if (queue.some((a) => a.toolUseId === action.payload!.toolUseId)) return;
        queue.push(action.payload);
      }
    },
    clearPendingApproval(state, action: PayloadAction<{ sessionId: string; toolUseId: string }>) {
      const { sessionId, toolUseId } = action.payload;
      const queue = state.pendingApprovalBySession[sessionId];
      if (queue) {
        state.pendingApprovalBySession[sessionId] = queue.filter(a => a.toolUseId !== toolUseId);
        if (state.pendingApprovalBySession[sessionId].length === 0) {
          delete state.pendingApprovalBySession[sessionId];
        }
      }
    },
    clearAllPendingApprovals(state, action: PayloadAction<string>) {
      delete state.pendingApprovalBySession[action.payload];
    },
    /** Keep only the cards the server still has open (sent on every connect). */
    syncPendingApprovals(state, action: PayloadAction<string[]>) {
      const open = new Set(action.payload);
      for (const [sid, queue] of Object.entries(state.pendingApprovalBySession)) {
        const kept = queue.filter((a) => open.has(a.toolUseId));
        if (kept.length) state.pendingApprovalBySession[sid] = kept;
        else delete state.pendingApprovalBySession[sid];
      }
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(loadMessages.pending, (state, action) => {
        state.loadingSessionIds[action.meta.arg] = true;
      })
      .addCase(loadMessages.fulfilled, (state, action) => {
        const { sessionId, messages, fetchedAt } = action.payload;
        // Keep optimistic user messages the fetch couldn't have seen: a send
        // racing an interrupt/error-triggered reload must not lose its bubble.
        // The next reload includes the persisted copy and drops these.
        const optimistic = (state.bySessionId[sessionId] ?? []).filter(
          (m) => m.id.startsWith("user-") && m.created_at > fetchedAt,
        );
        state.bySessionId[sessionId] = [...messages, ...optimistic];
        state.loadedSessionIds[sessionId] = true;
        delete state.loadingSessionIds[sessionId];
        delete state.errorBySessionId[sessionId];
      })
      .addCase(loadMessages.rejected, (state, action) => {
        delete state.loadingSessionIds[action.meta.arg];
      })
      .addCase(removeSession.fulfilled, (state, action) => {
        delete state.bySessionId[action.payload];
        delete state.loadedSessionIds[action.payload];
        delete state.errorBySessionId[action.payload];
        delete state.pendingApprovalBySession[action.payload];
        delete state.streamingSessions[action.payload];
        delete state.streamingBlocksBySessionId[action.payload];
      });
  },
});

export const {
  setSessionStreaming,
  setSessionError,
  addUserMessage,
  addAssistantMessage,
  addEventMessage,
  addToolResult,
  appendToolOutput,
  upsertInvocation,
  startContentBlock,
  appendContentDelta,
  stopContentBlock,
  clearStreamingContent,
  setPendingApproval,
  clearPendingApproval,
  clearAllPendingApprovals,
  syncPendingApprovals,
} = messagesSlice.actions;
export default messagesSlice.reducer;
