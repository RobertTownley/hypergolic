import { useCallback, useMemo, useState } from "react";
import { BlocksIcon } from "lucide-react";
import { useAppSelector } from "@/store";
import { selectSelectedBlock } from "@/store/catalogSlice";
import { selectActiveSessionId } from "@/store/selectors";
import { useAttachSelection } from "@/hooks/useAttachSelection";
import { useLineSelection, selectionBounds } from "@/hooks/useLineSelection";
import { EmptyState } from "@/shared/components/EmptyState";
import { Text } from "@/shared/components/Text";
import { SelectionBar } from "@/layout/SelectionBar";
import { CodeView } from "@/files/FileViewer/CodeView";
import { MarkdownView } from "@/files/FileViewer/MarkdownView";
import { cx } from "@/utils/cx";
import type { BuildingBlock } from "@/types/api";
import { BlockHeader } from "./BlockHeader";
import { SectionOutline } from "./SectionOutline";
import { blockSelection } from "./blocks";
import { markdownSections } from "./sections";
import viewerStyles from "@/files/FileViewer/FileViewer.module.css";
import styles from "./Catalog.module.css";

type BodyMode = "lines" | "rendered";

function ModeToggle({ mode, onChange }: { mode: BodyMode; onChange: (m: BodyMode) => void }) {
  return (
    <div className={styles.modeToggle} role="radiogroup" aria-label="Body view">
      {(["lines", "rendered"] as const).map((m) => (
        <button
          key={m}
          role="radio"
          aria-checked={mode === m}
          className={cx(styles.sourceBtn, mode === m && styles.sourceBtnActive)}
          onClick={() => onChange(m)}
        >
          {m === "lines" ? "Lines" : "Rendered"}
        </button>
      ))}
    </div>
  );
}

function BlockBody({ block }: { block: BuildingBlock }) {
  const attach = useAttachSelection();
  const canAttach = useAppSelector(selectActiveSessionId) !== null;
  const isMarkdown = block.language === "markdown";
  const [mode, setMode] = useState<BodyMode>(isMarkdown ? "rendered" : "lines");
  const sections = useMemo(() => (isMarkdown ? markdownSections(block.content) : []), [block.content, isMarkdown]);
  const { lineSelection, selecting, handleLineMouseDown, handleLineMouseEnter, clearSelection } = useLineSelection();
  // BlockViewer keys this by block, so a selection never outlives its block.
  const bounds = lineSelection ? selectionBounds(lineSelection) : null;

  const attachRange = useCallback(
    (start?: number, end?: number) => attach(blockSelection(block, start, end)),
    [attach, block],
  );
  const attachSelected = useCallback(() => {
    if (!bounds) return;
    attachRange(bounds.selStart, bounds.selEnd);
    clearSelection();
  }, [bounds, attachRange, clearSelection]);

  return (
    <>
      <BlockHeader block={block} canAttach={canAttach} onAttachAll={() => attachRange()} />
      <SectionOutline sections={sections} canAttach={canAttach} onAttach={attachRange} />
      <div className={styles.bodyToolbar}>
        <span className={styles.bodyHint}>
          {mode === "lines" ? "Click a line, shift-click or drag to extend, then attach" : "Rendered preview"}
        </span>
        {isMarkdown && <ModeToggle mode={mode} onChange={setMode} />}
      </div>
      {lineSelection && bounds && mode === "lines" && (
        <SelectionBar
          label={bounds.selStart === bounds.selEnd ? `Line ${bounds.selStart} selected` : `Lines ${bounds.selStart}-${bounds.selEnd} selected`}
          onAttach={canAttach ? attachSelected : undefined}
          onClear={clearSelection}
        />
      )}
      {block.content.trim() === "" ? (
        <Text className={styles.message}>No content.</Text>
      ) : mode === "rendered" ? (
        <MarkdownView content={block.content} />
      ) : (
        <CodeView
          content={block.content.replace(/\n$/, "")}
          language={block.language}
          selection={lineSelection}
          onLineMouseDown={handleLineMouseDown}
          onLineMouseEnter={handleLineMouseEnter}
          selecting={selecting}
          wrap
        />
      )}
    </>
  );
}

export function BlockViewer() {
  const block = useAppSelector(selectSelectedBlock);
  if (!block) {
    return (
      <EmptyState icon={<BlocksIcon />} text="Select a building block" className={viewerStyles.emptyState}>
        <span className={viewerStyles.emptyHint}>
          Review prompts, roles, skills, tools, workflows, projects, and sandboxes — and attach any line to the conversation
        </span>
      </EmptyState>
    );
  }
  return (
    <div className={cx(viewerStyles.container, styles.viewer)}>
      <div className={viewerStyles.contentArea}>
        <BlockBody key={`${block.kind}:${block.id}`} block={block} />
      </div>
    </div>
  );
}
