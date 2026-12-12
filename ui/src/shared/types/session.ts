import type { ToolInfo } from "./tools";

export type Effort = "low" | "medium" | "high" | "xhigh" | "max";

export type SessionStatus =
  | "idle"
  | "thinking"
  | "streaming"
  | "retrying"
  | "tool_use"
  | "truncating"
  | "awaiting_approval"
  | "awaiting_input"
  | "error"
  | "concluded"
  | "interrupted";

export interface SessionContext {
  tools: ToolInfo[];
  tools_count: number;
  tools_token_estimate: number;
  skills_summary: { total: number; activated: string[] };
  mcp_enabled: string[];
  prompt_token_estimate: number;
}

export interface Session {
  id: string;
  model: string;
  effort?: Effort | null;
  project_id: string;
  project_name: string;
  role: string;
  status: SessionStatus;
  created_at: string;
  updated_at: string;
  message_count: number;
  workflow_id: string | null;
  workflow_name: string | null;
  workflow_state_id: string | null;
  workflow_state_name: string | null;
  parent_id: string | null;
  description: string | null;
  conclusion_rating: number | null;
  conclusion_feedback: string | null;
  concluded_at: string | null;
  workspace_path?: string | null;
  workspace_branch?: string | null;
  base_branch?: string | null;
  workspace_status?:
    | "pending"
    | "creating"
    | "starting_sandbox"
    | "cloning"
    | "seeding"
    | "ready"
    | "create_failed"
    | "seed_failed"
    | null;
  active_watch_count?: number;
  staged_event_count?: number;
  context?: SessionContext | null;
}

export interface SessionWatchInfo {
  id: string;
  session_id: string;
  watcher_id: string;
  watcher_name: string;
  watch_key: string;
  params: Record<string, unknown>;
  status: string;
  next_check_at: string;
  last_checked_at: string | null;
  consecutive_errors: number;
  last_error: string | null;
  created_at: string;
}

export interface SessionEventInfo {
  id: string;
  session_id: string;
  watcher_id: string;
  watcher_name: string;
  watch_key: string;
  kind: string;
  title: string;
  body: string;
  data: Record<string, unknown> | null;
  status: string;
  created_at: string;
}

export interface SessionWatchState {
  watches: SessionWatchInfo[];
  events: SessionEventInfo[];
}

export interface ConcludePreview {
  branch_has_unmerged_commits: boolean;
  unmerged_count: number;
}
