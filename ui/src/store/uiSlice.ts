import { createSlice, createAsyncThunk, PayloadAction } from "@reduxjs/toolkit";
import type { CodeSelectionAttachment, CodeSelection, FileAttachment, SummaryRecallAttachment } from "@/types/api";
import { fetchSystemConfig, type ModelInfo, type WorkingHoursConfig } from "@/api/system";
import { FALLBACK_TRUNCATION_THRESHOLD } from "@/activity/constants";
import { setActiveSession, concludeSession } from "@/store/sessionsSlice";

export type LeftTab = "chat" | "sessions" | "git" | "files" | "help" | "projects" | "analytics" | "harness";

export type GitViewMode = "history" | "diff";

export type LedgerMode = "summary" | "trace";

export interface ForkNotice {
  sourceId: string;
  forkedId: string;
}

const LEDGER_MODE_KEY = "hypergolic.ledgerMode";

function storedLedgerMode(): LedgerMode {
  try {
    return globalThis.localStorage?.getItem(LEDGER_MODE_KEY) === "summary" ? "summary" : "trace";
  } catch {
    return "trace";
  }
}

let codeSelectionIdCounter = 0;
let summaryRecallIdCounter = 0;

export interface SessionDraft {
  text: string;
  fileAttachments: FileAttachment[];
  codeSelections: CodeSelectionAttachment[];
  summaryRecalls: SummaryRecallAttachment[];
  workflowId: string | null;
}

const emptyDraft: SessionDraft = {
  text: "",
  fileAttachments: [],
  codeSelections: [],
  summaryRecalls: [],
  workflowId: null,
};

export interface ConcludeDraft {
  rating: number;
  feedback: string;
  deleteWorkspace: boolean;
  deleteBranch: boolean;
}

const emptyConcludeDraft: ConcludeDraft = {
  rating: 3,
  feedback: "",
  deleteWorkspace: true,
  deleteBranch: true,
};

export const loadSystemConfig = createAsyncThunk(
  "ui/loadSystemConfig",
  async () => fetchSystemConfig(),
);

interface UIState {
  leftTab: LeftTab;
  gitView: GitViewMode;
  leftPanelCollapsed: boolean;
  rightPanelCollapsed: boolean;
  analyticsExpanded: boolean;
  collapsedSubSidebars: Partial<Record<LeftTab, boolean>>;
  drafts: Record<string, SessionDraft>;
  concludeDrafts: Record<string, ConcludeDraft>;
  mountedTerminalSessions: string[];
  models: ModelInfo[];
  defaultRole: string | null;
  defaultProject: string | null;
  truncationThreshold: number | null;
  workingHours: WorkingHoursConfig | null;
  ledgerMode: LedgerMode;
  forkNotice: ForkNotice | null;
}

const initialState: UIState = {
  ledgerMode: storedLedgerMode(),
  leftTab: "git",
  gitView: "history",
  leftPanelCollapsed: false,
  rightPanelCollapsed: false,
  analyticsExpanded: false,
  collapsedSubSidebars: {},
  drafts: {},
  concludeDrafts: {},
  mountedTerminalSessions: [],
  models: [],
  defaultRole: null,
  defaultProject: null,
  truncationThreshold: null,
  workingHours: null,
  forkNotice: null,
};

function ensureDraft(state: UIState, sessionId: string): SessionDraft {
  if (!state.drafts[sessionId]) {
    state.drafts[sessionId] = { ...emptyDraft, fileAttachments: [], codeSelections: [], summaryRecalls: [] };
  }
  return state.drafts[sessionId];
}

const uiSlice = createSlice({
  name: "ui",
  initialState,
  extraReducers: (builder) => {
    builder.addCase(loadSystemConfig.fulfilled, (state, action) => {
      state.models = action.payload.models;
      state.defaultRole = action.payload.default_role;
      state.defaultProject = action.payload.default_project;
      state.truncationThreshold = action.payload.truncate_token_threshold;
      state.workingHours = action.payload.working_hours;
    });
    builder.addCase(setActiveSession, (state, action) => {
      if (action.payload) state.leftTab = "git";
      if (action.payload && action.payload === state.forkNotice?.forkedId) state.forkNotice = null;
    });
    // concludeSession fires only on server-confirmed conclude; a
    // conclude_error leaves the draft intact so the re-opened modal
    // restores the user's rating/feedback/flags.
    builder.addCase(concludeSession, (state, action) => {
      delete state.concludeDrafts[action.payload.sessionId];
    });
  },
  reducers: {
    setLeftTab(state, action: PayloadAction<LeftTab>) {
      state.leftTab = action.payload;
    },
    setGitView(state, action: PayloadAction<GitViewMode>) {
      state.gitView = action.payload;
    },
    toggleLeftPanel(state) {
      state.leftPanelCollapsed = !state.leftPanelCollapsed;
    },
    setLeftPanelCollapsed(state, action: PayloadAction<boolean>) {
      state.leftPanelCollapsed = action.payload;
    },
    toggleRightPanel(state) {
      state.rightPanelCollapsed = !state.rightPanelCollapsed;
    },
    toggleAnalyticsExpanded(state) {
      state.analyticsExpanded = !state.analyticsExpanded;
    },
    toggleSubSidebar(state, action: PayloadAction<LeftTab>) {
      const tab = action.payload;
      state.collapsedSubSidebars[tab] = !state.collapsedSubSidebars[tab];
    },
    setLedgerMode(state, action: PayloadAction<LedgerMode>) {
      state.ledgerMode = action.payload;
    },
    toggleLedgerMode(state) {
      state.ledgerMode = state.ledgerMode === "trace" ? "summary" : "trace";
    },
    showForkNotice(state, action: PayloadAction<ForkNotice>) {
      state.forkNotice = action.payload;
    },
    dismissForkNotice(state) {
      state.forkNotice = null;
    },
    setDraftText(state, action: PayloadAction<{ sessionId: string; text: string }>) {
      ensureDraft(state, action.payload.sessionId).text = action.payload.text;
    },
    setDraftWorkflow(state, action: PayloadAction<{ sessionId: string; workflowId: string | null }>) {
      ensureDraft(state, action.payload.sessionId).workflowId = action.payload.workflowId;
    },
    setDraftFileAttachments(state, action: PayloadAction<{ sessionId: string; attachments: FileAttachment[] }>) {
      ensureDraft(state, action.payload.sessionId).fileAttachments = action.payload.attachments;
    },
    addDraftCodeSelection(state, action: PayloadAction<{ sessionId: string; selection: CodeSelection }>) {
      const draft = ensureDraft(state, action.payload.sessionId);
      draft.codeSelections.push({
        id: `code-sel-${++codeSelectionIdCounter}`,
        type: "code_selection",
        selection: action.payload.selection,
      });
    },
    addDraftSummaryRecall(
      state,
      action: PayloadAction<{ sessionId: string; summaryId: string; content: string }>,
    ) {
      const draft = ensureDraft(state, action.payload.sessionId);
      if (draft.summaryRecalls.some((a) => a.summaryId === action.payload.summaryId)) return;
      draft.summaryRecalls.push({
        id: `summary-recall-${++summaryRecallIdCounter}`,
        type: "summary_recall",
        summaryId: action.payload.summaryId,
        content: action.payload.content,
      });
    },
    removeDraftSummaryRecall(state, action: PayloadAction<{ sessionId: string; id: string }>) {
      const draft = ensureDraft(state, action.payload.sessionId);
      draft.summaryRecalls = draft.summaryRecalls.filter((a) => a.id !== action.payload.id);
    },
    removeDraftCodeSelection(state, action: PayloadAction<{ sessionId: string; id: string }>) {
      const draft = state.drafts[action.payload.sessionId];
      if (draft) {
        draft.codeSelections = draft.codeSelections.filter(
          (s) => s.id !== action.payload.id,
        );
      }
    },
    clearDraft(state, action: PayloadAction<string>) {
      delete state.drafts[action.payload];
    },
    setConcludeDraft(state, action: PayloadAction<{ sessionId: string } & Partial<ConcludeDraft>>) {
      const { sessionId, ...patch } = action.payload;
      state.concludeDrafts[sessionId] = {
        ...(state.concludeDrafts[sessionId] ?? emptyConcludeDraft),
        ...patch,
      };
    },
    mountTerminalSession(state, action: PayloadAction<string>) {
      if (!state.mountedTerminalSessions.includes(action.payload)) {
        state.mountedTerminalSessions.push(action.payload);
      }
    },
    unmountTerminalSession(state, action: PayloadAction<string>) {
      state.mountedTerminalSessions = state.mountedTerminalSessions.filter(
        (id) => id !== action.payload,
      );
    },
  },
});

export const selectModels = (state: { ui: UIState }): ModelInfo[] => state.ui.models;

export const selectDefaultModel = (state: { ui: UIState }): string | null =>
  state.ui.models.find((m) => m.is_default)?.key ?? null;

export const selectDefaultRole = (state: { ui: UIState }): string | null =>
  state.ui.defaultRole;

export const selectDefaultProject = (state: { ui: UIState }): string | null =>
  state.ui.defaultProject;

export const selectModelInfo = (state: { ui: UIState }, key: string): ModelInfo | undefined =>
  state.ui.models.find((m) => m.key === key);

export function modelLabel(models: ModelInfo[], key: string): string {
  return models.find((m) => m.key === key)?.label ?? key;
}

export const selectTruncationThreshold = (state: { ui: UIState }): number =>
  state.ui.truncationThreshold ?? FALLBACK_TRUNCATION_THRESHOLD;

export const selectWorkingHours = (state: { ui: UIState }): WorkingHoursConfig | null =>
  state.ui.workingHours;

export const selectGitView = (state: { ui: UIState }): GitViewMode => state.ui.gitView;

export const selectAnalyticsExpanded = (state: { ui: UIState }): boolean =>
  state.ui.analyticsExpanded;

export const selectSubSidebarCollapsed = (state: { ui: UIState }, tab: LeftTab): boolean =>
  Boolean(state.ui.collapsedSubSidebars[tab]);

export const selectLedgerMode = (state: { ui: UIState }): LedgerMode => state.ui.ledgerMode;

export const selectForkNotice = (state: { ui: UIState }): ForkNotice | null => state.ui.forkNotice;

export function storeLedgerMode(mode: LedgerMode) {
  try {
    globalThis.localStorage?.setItem(LEDGER_MODE_KEY, mode);
  } catch {
    return;
  }
}

export const selectDraft = (state: { ui: UIState }, sessionId: string | null): SessionDraft => {
  if (!sessionId) return emptyDraft;
  return state.ui.drafts[sessionId] ?? emptyDraft;
};

export const selectConcludeDraft = (state: { ui: UIState }, sessionId: string | null): ConcludeDraft => {
  if (!sessionId) return emptyConcludeDraft;
  return state.ui.concludeDrafts[sessionId] ?? emptyConcludeDraft;
};

export const {
  setLeftTab,
  setGitView,
  toggleLeftPanel,
  setLeftPanelCollapsed,
  toggleRightPanel,
  toggleAnalyticsExpanded,
  toggleSubSidebar,
  setLedgerMode,
  toggleLedgerMode,
  showForkNotice,
  dismissForkNotice,
  setDraftText,
  setDraftWorkflow,
  setDraftFileAttachments,
  addDraftCodeSelection,
  addDraftSummaryRecall,
  removeDraftSummaryRecall,
  removeDraftCodeSelection,
  clearDraft,
  setConcludeDraft,
  mountTerminalSession,
  unmountTerminalSession,
} = uiSlice.actions;
export default uiSlice.reducer;
