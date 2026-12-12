import { memo, useLayoutEffect, useRef, useState } from "react";
import { ChevronRightIcon, LightbulbIcon } from "lucide-react";
import { Chip, ScrollBox } from "@/shared/components";
import { MarkdownContent } from "@/chat/MarkdownContent";
import { estimateTokens, formatTokenCount } from "../callPreview";
import { Elapsed } from "./Elapsed";
import { cx } from "@/utils/cx";
import styles from "./items.module.css";

interface ThinkProps {
  text: string;
  live?: boolean;
  startedAt?: number;
}

/** Concluding sentence — usually the actual decision rather than opening throat-clearing. */
function conclusion(text: string): string {
  const body = text.replace(/^\s*(?:\*\*[^\n*]+\*\*|#+\s+[^\n]+)\s*$/gm, "").trim() || text;
  const paragraphs = body
    .split(/\n\s*\n/)
    .map((p) =>
      p
        .replace(/^#+\s*/, "")
        .replace(/\*\*([^*]+)\*\*/g, "$1")
        .replace(/`([^`]+)`/g, "$1")
        .replace(/\s+/g, " ")
        .trim(),
    )
    .filter(Boolean);
  const lastParagraph = paragraphs[paragraphs.length - 1] ?? "";
  const sentences = lastParagraph.split(/(?<=[.!?]['")\]]*)\s+/).filter(Boolean);
  const last = sentences[sentences.length - 1] ?? lastParagraph;
  return last.length > 140 ? `${last.slice(0, 140)}…` : last;
}

/**
 * Reasoning block.
 * - While live: renders a calm 3-line frosted-top tail viewport with elapsed
 *   time and streaming token estimate so waiting feels grounded without jumping
 *   layout height. Click to expand full height.
 * - Finished (shown in trace mode): expanded inline by default, collapsible to a
 *   1-line summary on click.
 */
export const Think = memo(function Think({ text, live = false, startedAt }: ThinkProps) {
  const [liveExpanded, setLiveExpanded] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  const tailRef = useRef<HTMLDivElement>(null);
  const innerRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!live || liveExpanded) return;
    const outer = tailRef.current;
    const inner = innerRef.current;
    if (!outer || !inner) return;
    setOverflowing(inner.offsetHeight > outer.clientHeight + 1);
  }, [live, liveExpanded, text]);

  if (!text.trim() && !live) return null;

  const tokenLabel = formatTokenCount(estimateTokens(text));

  if (live) {
    return (
      <div className={styles.thinkLive}>
        <button
          type="button"
          className={styles.thinkHead}
          aria-expanded={liveExpanded}
          onClick={() => setLiveExpanded((e) => !e)}
        >
          <LightbulbIcon className={styles.thinkIcon} />
          <span>Thinking</span>
          {startedAt !== undefined && <Elapsed since={startedAt} />}
          {text.trim() && <span className={styles.thinkTok}>{tokenLabel}</span>}
          <span className={styles.dots}>●●●</span>
        </button>
        {text.trim() && (
          liveExpanded ? (
            <ScrollBox lines={18} className={styles.thinkBody}>
              <MarkdownContent text={text} />
            </ScrollBox>
          ) : (
            <div ref={tailRef} className={cx(styles.thinkTail, overflowing && styles.thinkTailFaded)}>
              <div ref={innerRef} className={styles.thinkTailInner}>
                {text.trimEnd().replace(/\n{2,}/g, "\n")}
              </div>
            </div>
          )
        )}
      </div>
    );
  }

  if (collapsed) {
    return (
      <button
        type="button"
        className={styles.thinkLine}
        aria-expanded={false}
        onClick={() => setCollapsed(false)}
      >
        <LightbulbIcon className={styles.thinkIcon} />
        <span className={styles.thinkLead}>{conclusion(text)}</span>
        <Chip>{tokenLabel}</Chip>
        <ChevronRightIcon className={styles.thinkCaret} />
      </button>
    );
  }

  return (
    <div className={styles.think}>
      <button
        type="button"
        className={styles.thinkHead}
        aria-expanded={true}
        onClick={() => setCollapsed(true)}
      >
        <LightbulbIcon className={styles.thinkIcon} />
        <span>Thought</span>
        <Chip>{tokenLabel}</Chip>
        <ChevronRightIcon className={cx(styles.thinkCaret, styles.thinkCaretOpen)} />
      </button>
      <ScrollBox lines={28} className={cx(styles.thinkBody, styles.plain)}>
        <MarkdownContent text={text} />
      </ScrollBox>
    </div>
  );
});
