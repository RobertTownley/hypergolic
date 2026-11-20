import { createElement } from "react";
import { MarkdownContent, ThrottledMarkdown } from "@/chat/MarkdownContent";
import { Chip } from "@/shared/components";
import type { RoleOutputSpec } from "@/types/api";
import { toChipTone } from "./blocks";
import { extractStreamingPreview, parseStructuredOutput } from "./parseOutput";
import { GenericOutputView, getOutputRenderer } from "./renderers";
import styles from "./RoleOutput.module.css";

interface RoleOutputProps {
  text: string;
  spec?: RoleOutputSpec | null;
  live?: boolean;
  onQuickReply?: (text: string) => void;
}

export function RoleOutput({ text, spec, live = false, onQuickReply }: RoleOutputProps) {
  if (live) {
    const preview = extractStreamingPreview(text, spec);
    if (!preview.isJson) {
      return text ? <ThrottledMarkdown text={text} /> : null;
    }
    const hideHeader = spec?.renderer === "chat" && preview.outcome === "respond";
    return (
      <div className={styles.root}>
        {preview.outcome && !hideHeader && (
          <div className={styles.header}>
            <Chip tone={toChipTone(preview.outcomeSpec?.tone)}>
              {preview.outcomeSpec?.label ?? preview.outcome.replace(/_/g, " ")}
            </Chip>
          </div>
        )}
        {preview.body ? <ThrottledMarkdown text={preview.body} /> : null}
      </div>
    );
  }

  const parsed = parseStructuredOutput(text, spec);
  if (!parsed) {
    return <MarkdownContent text={text} />;
  }

  const renderer = getOutputRenderer(spec?.renderer) ?? GenericOutputView;
  return createElement(renderer, { parsed, spec, onQuickReply });
}
