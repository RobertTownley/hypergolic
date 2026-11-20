import { useCallback } from "react";
import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { codeTheme } from "@/shared/codeTheme";
import type { LineSelection } from "@/hooks/useLineSelection";
import styles from "./FileViewer.module.css";

interface CodeViewProps {
  content: string;
  language: string;
  selection: LineSelection | null;
  onLineMouseDown: (lineNumber: number, shiftKey: boolean) => void;
  onLineMouseEnter: (lineNumber: number) => void;
  selecting: boolean;
  /** Soft-wrap long lines, with wrapped text hanging past the line number. */
  wrap?: boolean;
}

// Line-number gutter width (minWidth + paddingRight below); wrapped lines hang by this much.
const GUTTER = "4em";

export function CodeView({ content, language, selection, onLineMouseDown, onLineMouseEnter, selecting, wrap = false }: CodeViewProps) {
  const lineProps = useCallback(
    (lineNumber: number) => {
      const isSelected =
        selection !== null &&
        lineNumber >= Math.min(selection.start, selection.end) &&
        lineNumber <= Math.max(selection.start, selection.end);

      return {
        style: {
          background: isSelected ? "rgb(var(--rgb-primary) / 0.15)" : undefined,
          display: "block",
          cursor: selecting ? "grabbing" : "pointer",
          ...(wrap && {
            whiteSpace: "pre-wrap",
            overflowWrap: "anywhere",
            paddingLeft: GUTTER,
            textIndent: `-${GUTTER}`,
          }),
        } as React.CSSProperties,
        onMouseDown: (e: React.MouseEvent) => {
          e.preventDefault();
          onLineMouseDown(lineNumber, e.shiftKey);
        },
        onMouseEnter: () => {
          onLineMouseEnter(lineNumber);
        },
      };
    },
    [selection, onLineMouseDown, onLineMouseEnter, selecting, wrap],
  );

  return (
    <div className={styles.codeWrapper}>
      <SyntaxHighlighter
        style={codeTheme}
        language={language}
        showLineNumbers
        wrapLines
        wrapLongLines={wrap}
        lineProps={lineProps}
        customStyle={{
          margin: 0,
          borderRadius: 0,
          fontSize: 13,
          lineHeight: 1.6,
          background: "var(--color-bg-base)",
          minHeight: "100%",
        }}
        lineNumberStyle={{
          minWidth: "3em",
          paddingRight: "1em",
          color: "var(--color-text-muted)",
          userSelect: "none",
          textIndent: 0,
        }}
      >
        {content}
      </SyntaxHighlighter>
    </div>
  );
}
