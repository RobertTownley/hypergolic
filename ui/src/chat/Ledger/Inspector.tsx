import { useEffect } from "react";
import { XIcon } from "lucide-react";
import { Base64Image, Chip, IconButton } from "@/shared/components";
import { MarkdownContent } from "@/chat/MarkdownContent";
import { useLedgerContext } from "./LedgerContext";
import { estimateTokens, formatTokenCount, outputTokensOf } from "./callPreview";
import { renderAnsi } from "./ansi";
import { GitDeltaDiff } from "./items/GitDeltaStrip";
import { cx } from "@/utils/cx";
import styles from "./Ledger.module.css";

function formatSequence(seq?: number | [number, number]): string {
  if (seq === undefined) return "";
  if (Array.isArray(seq)) return seq[0] === seq[1] ? ` #${seq[0]}` : ` #${seq[0]}\u2013${seq[1]}`;
  return ` #${seq}`;
}

/**
 * The full payload of one call, thinking block, or turn diff, docked beside
 * the transcript rather than covering it: reading a 4000-line result shouldn't
 * hide the conversation that produced it, and the ledger keeps its scroll
 * position while you read.
 */
export function Inspector() {
  const { inspected, closeInspector } = useLedgerContext();

  useEffect(() => {
    if (!inspected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeInspector();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [inspected, closeInspector]);

  if (!inspected) return null;

  if (inspected.kind === "thinking") {
    const totalTok = inspected.blocks.reduce((sum, b) => sum + estimateTokens(b), 0);
    return (
      <aside className={styles.inspector} aria-label="Thinking detail">
        <header className={styles.inspectorHead}>
          <span className={styles.inspectorTitle}>{`Thought${formatSequence(inspected.sequence)}`}</span>
          <Chip>{formatTokenCount(totalTok)}</Chip>
          <span className={styles.spacer} />
          <IconButton icon={<XIcon />} onClick={closeInspector} tooltip="Close (esc)" />
        </header>
        <div className={styles.inspectorSections}>
          <section className={cx(styles.inspectorSection, styles.outputSection)} aria-label="thinking">
            <div className={styles.sectionBody}>
              {inspected.blocks.map((block, i) => (
                <div key={i} className={styles.thinkingBlock}>
                  <MarkdownContent text={block} />
                </div>
              ))}
            </div>
          </section>
        </div>
      </aside>
    );
  }

  if (inspected.kind === "diff") {
    return (
      <aside className={styles.inspector} aria-label="Changes detail">
        <header className={styles.inspectorHead}>
          <span className={styles.inspectorTitle}>{`Changes${formatSequence(inspected.sequence)}`}</span>
          <span className={styles.spacer} />
          <IconButton icon={<XIcon />} onClick={closeInspector} tooltip="Close (esc)" />
        </header>
        <div className={styles.inspectorSections}>
          <section className={cx(styles.inspectorSection, styles.outputSection)} aria-label="diff">
            <div className={styles.sectionBody}>
              <GitDeltaDiff delta={inspected.delta} />
            </div>
          </section>
        </div>
      </aside>
    );
  }

  const { call } = inspected;
  const { output, form, label, input, status, skill, meta } = call;
  const prose = form === "subagent" || skill !== undefined;
  const outTokens = outputTokensOf(output, meta);
  const gitDelta = meta?.git_delta;

  return (
    <aside className={styles.inspector} aria-label={`${label} detail`}>
      <header className={styles.inspectorHead}>
        <span className={styles.inspectorTitle}>{label}</span>
        <Chip tone={status === "error" ? "error" : status === "ok" ? "ok" : "warning"}>{status}</Chip>
        <span className={styles.spacer} />
        <IconButton icon={<XIcon />} onClick={closeInspector} tooltip="Close (esc)" />
      </header>
      <div className={styles.inspectorSections}>
        {gitDelta && gitDelta.repos.length > 0 && (
          <section className={cx(styles.inspectorSection, styles.diffSection)} aria-label="changes">
            <div className={styles.sectionLabel}>changes</div>
            <div className={styles.sectionBody}>
              <GitDeltaDiff delta={gitDelta} />
            </div>
          </section>
        )}
        <section className={cx(styles.inspectorSection, styles.inputSection)} aria-label="input">
          <div className={styles.sectionLabel}>
            input <span className={styles.sectionMeta}>{formatTokenCount(estimateTokens(input))}</span>
          </div>
          <div className={styles.sectionBody}>
            <pre className={styles.inspectorPre}>{input || "(none)"}</pre>
          </div>
        </section>
        <section className={cx(styles.inspectorSection, styles.outputSection)} aria-label="output">
          <div className={styles.sectionLabel}>
            output <span className={styles.sectionMeta}>{formatTokenCount(outTokens.count, outTokens.exact)}</span>
          </div>
          <div className={styles.sectionBody}>
            {output.images.map((image, i) => (
              <Base64Image key={i} block={image} alt="Tool result" className={styles.inspectorImage} />
            ))}
            {prose ? (
              <MarkdownContent text={output.text} />
            ) : (
              <pre className={styles.inspectorPre}>
                {renderAnsi(output.text) || (output.images.length ? "" : status === "pending" ? "(still running)" : "(empty)")}
              </pre>
            )}
          </div>
        </section>
      </div>
    </aside>
  );
}
