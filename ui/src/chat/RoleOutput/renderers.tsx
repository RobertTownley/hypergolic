import type { ComponentType } from "react";
import { Chip } from "@/shared/components";
import { MarkdownContent } from "@/chat/MarkdownContent";
import type { FieldUiSpec, OutcomeUiSpec, RoleOutputSpec } from "@/types/api";
import { FieldBlock, toChipTone } from "./blocks";
import type { ParsedRoleOutput } from "./parseOutput";
import styles from "./RoleOutput.module.css";

export interface OutputRendererProps {
  parsed: ParsedRoleOutput;
  spec?: RoleOutputSpec | null;
  onQuickReply?: (text: string) => void;
}

export type OutputRendererComponent = ComponentType<OutputRendererProps>;

const registry = new Map<string, OutputRendererComponent>();

export function registerOutputRenderer(name: string, component: OutputRendererComponent) {
  registry.set(name, component);
}

export function getOutputRenderer(name?: string | null): OutputRendererComponent | undefined {
  return name ? registry.get(name) : undefined;
}

function OutcomeHeader({ outcome, spec }: { outcome: string; spec?: OutcomeUiSpec }) {
  const label = spec?.label ?? outcome.replace(/_/g, " ");
  return (
    <div className={styles.header}>
      <Chip tone={toChipTone(spec?.tone)}>{label}</Chip>
    </div>
  );
}

/**
 * Default renderer for any user-provided or unregistered role output format.
 * Renders the outcome badge followed by each field using its declared UI block.
 */
export function GenericOutputView({ parsed, onQuickReply }: OutputRendererProps) {
  const fields: FieldUiSpec[] =
    parsed.outcomeSpec?.fields ??
    Object.keys(parsed.data)
      .filter((k) => k !== "outcome")
      .map((name) => ({ name, component: "markdown" as const }));

  return (
    <div className={styles.root} data-role-output={parsed.outcome}>
      <OutcomeHeader outcome={parsed.outcome} spec={parsed.outcomeSpec} />
      {fields.map((field, i) => (
        <FieldBlock
          key={field.name ?? i}
          spec={field}
          value={field.name ? parsed.data[field.name] : undefined}
          onQuickReply={onQuickReply}
        />
      ))}
    </div>
  );
}

/**
 * Built-in "chat" renderer (generalist):
 * - "respond" renders seamlessly as clean prose + optional quick-reply chips (no badge chrome).
 * - "done" / "blocked" show a clear status badge header with their structured blocks.
 */
function ChatOutputView(props: OutputRendererProps) {
  const { parsed, onQuickReply } = props;
  if (parsed.outcome === "respond") {
    const message = typeof parsed.data.message === "string" ? parsed.data.message : "";
    const options = parsed.data.options;
    const optionsSpec = parsed.outcomeSpec?.fields.find((f) => f.name === "options") ?? {
      name: "options",
      component: "chips" as const,
      hide_empty: true,
    };
    return (
      <div className={styles.root} data-role-output="respond">
        {message && <MarkdownContent text={message} />}
        <FieldBlock spec={optionsSpec} value={options} onQuickReply={onQuickReply} />
      </div>
    );
  }
  return <GenericOutputView {...props} />;
}

registerOutputRenderer("chat", ChatOutputView);
registerOutputRenderer("task", GenericOutputView);
registerOutputRenderer("review", GenericOutputView);
registerOutputRenderer("research", GenericOutputView);
registerOutputRenderer("editor", GenericOutputView);
