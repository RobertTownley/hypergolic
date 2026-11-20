export type OutputTone = "neutral" | "info" | "success" | "warning" | "danger";

export interface FieldUiSpec {
  name?: string;
  component:
    | "markdown"
    | "text"
    | "callout"
    | "badge"
    | "code"
    | "file_ref"
    | "file_list"
    | "chips"
    | "kv"
    | "record"
    | "list"
    | "table";
  label?: string;
  optional?: boolean;
  tone?: OutputTone;
  mono?: boolean;
  language?: string;
  values?: string[];
  tones?: Record<string, OutputTone>;
  collapsible?: boolean;
  hide_empty?: boolean;
  item?: FieldUiSpec;
  fields?: FieldUiSpec[];
}

export interface OutcomeUiSpec {
  label: string;
  terminal: boolean;
  failed?: boolean;
  tone: OutputTone;
  fields: FieldUiSpec[];
}

export interface RoleOutputSpec {
  renderer?: string | null;
  outcomes: Record<string, OutcomeUiSpec>;
}

export interface RoleInfo {
  id: string;
  name: string;
  source: string;
  output_format?: RoleOutputSpec | null;
}

export interface SkillInfo {
  id: string;
  name: string;
  description: string;
  source: string;
}

export interface PromptPartInfo {
  source: string;
  content: string;
  token_estimate: number;
}

interface WorkflowToolInfo {
  id: string;
  name: string;
  description: string;
}

interface WorkflowOutputSchemaInfo {
  outcome: string;
  next_state: string | null;
  artifact_id: string | null;
  requires_approval: boolean;
  display: Record<string, string> | null;
  schema_def: Record<string, unknown>;
}

interface WorkflowSkillInfo {
  id: string;
  name: string;
}

interface WorkflowStateInfo {
  id: string;
  name: string;
  prompt_path: string | null;
  skills: WorkflowSkillInfo[];
  tools: WorkflowToolInfo[];
  truncate_on_entry: boolean;
  include_artifacts: string[];
  output_schemas: WorkflowOutputSchemaInfo[];
}

export interface WorkflowInfo {
  id: string;
  name: string;
  description: string;
  prompt_path: string | null;
  initial_state: string;
  states: WorkflowStateInfo[];
}
