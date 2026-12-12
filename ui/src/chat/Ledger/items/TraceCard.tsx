import { Fragment, memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useAppSelector } from "@/store";
import { Base64Image, Chip } from "@/shared/components";
import type { ToolInvocation } from "@/types/api";
import { useInspectorSync, useLedgerContext } from "../LedgerContext";
import { estimateTokens, formatTokenCount, outputTokensOf, splitStderr } from "../callPreview";
import { renderAnsi } from "../ansi";
import type { LedgerCall } from "../ledgerModel";
import {
  approvalOf, durationOf, formatDuration, isLive, paramChips, paramEntries, sizeOf, tally, titleOf,
} from "../invocationView";
import { StatusChip } from "./StatusChip";
import { parseStructuredCommand } from "./parseStructuredCommand";
import { StructuredCommand } from "./StructuredCommand";
import { cx } from "@/utils/cx";
import styles from "./Trace.module.css";
import itemStyles from "./items.module.css";

const EMPTY: ToolInvocation[] = [];

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const id = window.setTimeout(() => setCopied(false), 1200);
    return () => window.clearTimeout(id);
  }, [copied]);
  return (
    <button
      type="button"
      className={cx(styles.link, copied && styles.linkActive)}
      onClick={() => {
        void navigator.clipboard?.writeText(text);
        setCopied(true);
      }}
    >
      {copied ? "copied" : "copy"}
    </button>
  );
}

function Box({ pinned, className, children }: { pinned: boolean; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLPreElement>(null);
  useLayoutEffect(() => {
    if (pinned && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  });
  return <pre ref={ref} className={cx(styles.box, className)}>{children}</pre>;
}

function SectionHead({ label, meta, text, extra, actions }: {
  label: string;
  meta?: string;
  text?: string;
  extra?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className={styles.secHead}>
      <span className={styles.label}>{label}</span>
      {meta && <span>{meta}</span>}
      {extra}
      <span className={styles.secRight}>
        {actions}
        {text !== undefined && <CopyButton text={text} />}
      </span>
    </div>
  );
}

function pretty(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function InvocationDetail({ inv }: { inv: ToolInvocation }) {
  const [raw, setRaw] = useState(false);
  const entries = paramEntries(inv);
  const output = [inv.stdout, inv.stderr && `[stderr]\n${inv.stderr}`].filter(Boolean).join("\n");
  const total = inv.stdout_size + inv.stderr_size;
  const truncated = total > inv.stdout.length + inv.stderr.length;
  return (
    <div className={styles.detail}>
      <div className={styles.secHead}>
        <span className={styles.label}>params</span>
        <span className={styles.tabs}>
          <button type="button" className={cx(styles.tab, !raw && styles.on)} onClick={() => setRaw(false)}>decoded</button>
          <button type="button" className={cx(styles.tab, raw && styles.on)} onClick={() => setRaw(true)}>raw</button>
        </span>
        <span className={styles.secRight}>
          <CopyButton text={JSON.stringify(inv.params, null, 2)} />
        </span>
      </div>
      {raw ? (
        <pre className={cx(styles.box, styles.tall)}>{JSON.stringify(inv.params, null, 2)}</pre>
      ) : (
        <div className={styles.pgrid}>
          {entries.map(([k, v]) => {
            const text = pretty(v);
            return (
              <Fragment key={k}>
                <span className={styles.pkey}>{k}</span>
                {text.includes("\n") ? (
                  <span className={styles.pval}><pre className={cx(styles.box, styles.tall, styles.wrap)}>{text}</pre></span>
                ) : (
                  <span className={styles.pval}>{text}</span>
                )}
              </Fragment>
            );
          })}
        </div>
      )}
      {(output || inv.status !== "running") && (
        <>
          <SectionHead
            label="result"
            meta={truncated ? `${sizeOf(output)} (truncated)` : sizeOf(output)}
            text={output}
            extra={inv.exit_code != null && inv.exit_code !== 0 ? <span>exit {inv.exit_code}</span> : undefined}
          />
          <Box pinned={isLive(inv.status)} className={styles.tall}>{renderAnsi(output) || "(empty)"}</Box>
        </>
      )}
    </div>
  );
}

function InvocationRow({ inv }: { inv: ToolInvocation }) {
  const [open, setOpen] = useState(false);
  const { name, detail } = titleOf(inv);
  const approval = approvalOf(inv);
  const ms = durationOf(inv);
  const size = inv.stdout_size + inv.stderr_size;
  return (
    <>
      <div
        role="button"
        tabIndex={0}
        aria-expanded={open}
        className={cx(styles.row, open && styles.open)}
        onClick={() => setOpen(!open)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setOpen(!open);
          }
        }}
      >
        <span><span className={cx(styles.dot, styles[inv.status])} /></span>
        <span className={styles.name}>
          {name}
          {detail && <span className={styles.nameDetail}>{detail}</span>}
        </span>
        <span className={styles.params}>
          {paramChips(inv).map((c) => (
            <span key={c.key} className={cx(styles.kv, c.blob && styles.blob)}>
              <span className={styles.kvKey}>{c.key}</span>
              {c.value}
            </span>
          ))}
        </span>
        <span className={cx(styles.approval, inv.status === "denied" && styles.denied, inv.status === "awaiting_approval" && styles.awaiting)}>
          {approval}
        </span>
        <span className={styles.num}>{ms != null ? `${formatDuration(ms)}${isLive(inv.status) ? "…" : ""}` : ""}</span>
        <span className={styles.num}>{size > 0 ? formatTokenCount(estimateTokens(inv.stdout + inv.stderr)) : ""}</span>
      </div>
      {inv.status === "denied" && inv.denial_reason && <span className={styles.reason}>{inv.denial_reason}</span>}
      {open && <InvocationDetail inv={inv} />}
    </>
  );
}

function Invocations({ invocations }: { invocations: ToolInvocation[] }) {
  const { total, failed, denied } = tally(invocations);
  const meta = [`${total}`, failed && `${failed} failed`, denied && `${denied} denied`].filter(Boolean).join(" · ");
  return (
    <div className={styles.sec} data-testid="invocations">
      <SectionHead label="tool invocations" meta={meta} />
      <div className={styles.inv}>
        {invocations.map((inv) => <InvocationRow key={inv.id} inv={inv} />)}
      </div>
    </div>
  );
}

export const TraceCard = memo(function TraceCard({ call }: { call: LedgerCall }) {
  const { toggleInspect, inspected } = useLedgerContext();
  useInspectorSync(call);
  const [wrapOutput, setWrapOutput] = useState(true);
  const [showRawInput, setShowRawInput] = useState(false);
  const pending = call.status === "pending";
  const liveOutput = useAppSelector((s) => (pending ? s.messages.liveToolOutputByToolUseId[call.id] : undefined));
  const liveInvocations = useAppSelector((s) => (pending ? s.messages.liveInvocationsByToolUseId[call.id] : undefined));
  const invocations = call.invocations.length ? call.invocations : liveInvocations ?? EMPTY;
  const awaiting = invocations.some((i) => i.status === "awaiting_approval");
  const open = inspected?.kind === "call" && inspected.id === call.id;

  const { output } = call;
  const stdout = pending ? liveOutput ?? "" : output.stderr ? splitStderr(output.text).stdout : output.text;
  const structured = call.form === "command" && !call.writing && call.input
    ? parseStructuredCommand(call.input)
    : null;
  const inputSize = call.inputTokens !== undefined
    ? formatTokenCount(call.inputTokens)
    : call.input
      ? sizeOf(call.input)
      : null;
  const stdoutLineCount = stdout ? stdout.replace(/\n$/, "").split("\n").length : 0;

  return (
    <div
      className={cx(
        styles.card,
        call.status === "error" && styles.error,
        pending && !call.queued && styles.pending,
        pending && call.queued && styles.queued,
        open && styles.inspected,
      )}
      data-testid="trace-card"
    >
      <div className={styles.head}>
        <button type="button" className={styles.headToggle} aria-pressed={open} onClick={() => toggleInspect(call)}>
          <span className={styles.sigil}>{call.form === "command" ? "$" : "▸"}</span>
          <span className={styles.tool}>{call.label}</span>
          {awaiting ? <Chip tone="warning">awaiting approval</Chip> : <StatusChip call={call} />}
        </button>
        <span className={styles.headRight}>
          {inputSize && (
            <span className={cx(styles.headMeta, call.inputTruncated && styles.headMetaProminent)}>
              {inputSize}
            </span>
          )}
          {structured && (
            <button
              type="button"
              className={cx(styles.link, showRawInput && styles.linkActive)}
              onClick={() => setShowRawInput((v) => !v)}
            >
              {showRawInput ? "parsed" : "raw"}
            </button>
          )}
          {call.input && <CopyButton text={call.input} />}
          <button
            type="button"
            className={cx(styles.link, open && styles.linkActive)}
            onClick={() => toggleInspect(call)}
          >
            inspector ↗
          </button>
        </span>
      </div>

      {(call.input || (pending && call.writing)) && (
        <div className={styles.sec}>
          {structured && !showRawInput ? (
            <StructuredCommand parsed={structured} />
          ) : (
            <Box pinned={pending && !!call.writing} className={styles.wrap}>
              {call.input}
              {call.inputTruncated && (
                <span className={styles.truncatedMark}>{pending && call.writing ? "\n… " : "\n…"}</span>
              )}
              {pending && call.writing && <span className={styles.cursor} />}
            </Box>
          )}
        </div>
      )}

      {invocations.length > 0 && <Invocations invocations={invocations} />}

      {pending && !call.writing && !call.queued && !stdout && (
        <div className={styles.waiting}>
          waiting for output<span className={styles.cursor} />
        </div>
      )}
      {stdout && (
        <div className={styles.sec}>
          <SectionHead
            label="output"
            meta={(() => {
              const t = outputTokensOf(call.output, call.meta);
              const parts = [];
              if (stdoutLineCount > 6) parts.push(`${stdoutLineCount.toLocaleString()} lines`);
              parts.push(formatTokenCount(t.count, t.exact));
              return parts.join(" · ");
            })()}
            text={stdout}
            extra={pending ? <Chip tone="info">streaming</Chip> : undefined}
            actions={
              <button
                type="button"
                className={cx(styles.link, wrapOutput && styles.linkActive)}
                aria-pressed={wrapOutput}
                onClick={() => setWrapOutput((w) => !w)}
              >
                wrap
              </button>
            }
          />
          <Box pinned={pending} className={cx(wrapOutput && styles.wrap)}>
            {renderAnsi(stdout)}
            {pending && <span className={styles.cursor} />}
          </Box>
        </div>
      )}
      {!pending && output.stderr && (
        <div className={styles.stderr}>
          <span className={styles.stderrTag}>stderr</span>
          <pre className={styles.box}>{renderAnsi(output.stderr)}</pre>
        </div>
      )}
      {!pending && output.images.length > 0 && (
        <div className={itemStyles.shots}>
          {output.images.map((image, i) => (
            <Base64Image key={i} block={image} alt="Tool result" className={itemStyles.shot} />
          ))}
        </div>
      )}
    </div>
  );
});
