import { memo, useMemo } from "react";
import { useAppSelector } from "@/store";
import type { StreamingBlock } from "@/store/messagesSlice";
import { selectLedgerMode } from "@/store/uiSlice";
import { Think } from "./items/Think";
import { Call } from "./items/Turn";
import { ThrottledMarkdown } from "@/chat/MarkdownContent";
import type { LedgerCall } from "./ledgerModel";
import {
  formOf,
  inputText,
  partialCommand,
  partialCommandPreview,
  headlineOf,
  previewOf,
  EMPTY_OUTPUT,
  type CallForm,
} from "./callPreview";
import items from "./items/items.module.css";

function decodedStoppedInput(name: string | undefined, form: CallForm, rawJson: string): string {
  if (rawJson) {
    try {
      const parsed: unknown = JSON.parse(rawJson);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return inputText(name, parsed as Record<string, unknown>);
      }
    } catch {
    }
  }
  return form === "command" ? partialCommand(rawJson, Number.POSITIVE_INFINITY) : "";
}

/** A call announced by the stream: named, but its input is still arriving. */
function liveCall(block: StreamingBlock, index: number): LedgerCall {
  const label = block.display_name ?? block.name ?? "tool";
  const form = formOf(block.name);
  const stopped = block.stoppedAt !== undefined;
  const rawJson = block.partialJson ?? "";
  let typed = "";
  let inputTruncated = false;
  let inputTokens: number | undefined;
  if (stopped) {
    typed = decodedStoppedInput(block.name, form, rawJson);
  } else if (form === "command") {
    const preview = partialCommandPreview(rawJson);
    typed = preview.text;
    inputTruncated = preview.truncated;
    if (preview.truncated) inputTokens = preview.estimatedTokens;
  }
  const shown = typed.trim() ? typed : label;
  return {
    id: block.id ?? `live-${index}`,
    tool: block.name ?? "tool",
    label,
    form,
    status: "pending",
    writing: !stopped,
    queued: stopped,
    startedAt: block.startedAt,
    stoppedAt: block.stoppedAt,
    inputTruncated,
    inputTokens,
    input: shown,
    headline: headlineOf(shown),
    preview: previewOf(shown),
    output: EMPTY_OUTPUT,
    invocations: [],
  };
}

const LiveToolCall = memo(function LiveToolCall({ block, index }: { block: StreamingBlock; index: number }) {
  const call = useMemo(() => liveCall(block, index), [block, index]);
  return <Call call={call} rich={false} />;
});

/**
 * The turn in flight. Rendered from streaming deltas rather than messages, so
 * it re-renders per token — which is why it is its own component and why the
 * finished transcript above it is memoized away from these updates.
 */
export const LiveTurn = memo(function LiveTurn({ blocks }: { blocks: StreamingBlock[] }) {
  const last = blocks.length - 1;
  const trace = useAppSelector(selectLedgerMode) === "trace";
  return (
    <div className={items.turn}>
      {blocks.map((block, i) => {
        if (!block) return null;
        if (block.type === "thinking") {
          const stopped = block.stoppedAt !== undefined || i !== last;
          if (!stopped) {
            return <Think key={i} text={block.thinking ?? ""} live startedAt={block.startedAt} />;
          }
          return trace ? <Think key={i} text={block.thinking ?? ""} /> : null;
        }
        if (block.type === "text") {
          return (
            <div key={i} data-agent-prose className={items.prose}>
              {block.text ? <ThrottledMarkdown text={block.text} /> : null}
              {i === last && block.stoppedAt === undefined && <span className={items.cursor} />}
            </div>
          );
        }
        if (block.type === "tool_call") {
          // A row, as it will be once persisted: the stream must not show a
          // card that folds to a row the moment the message lands.
          return <LiveToolCall key={i} block={block} index={i} />;
        }
        return null;
      })}
    </div>
  );
});
