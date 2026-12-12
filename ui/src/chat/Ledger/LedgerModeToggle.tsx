import { useCallback, useState } from "react";
import { CircleCheckIcon, CopyIcon, DownloadIcon, EllipsisVerticalIcon, GitBranchIcon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { selectIsSessionStreaming } from "@/store/selectors";
import { selectLedgerMode, setLedgerMode, type LedgerMode } from "@/store/uiSlice";
import { DropdownMenu, type MenuItem } from "@/shared/components/DropdownMenu";
import { Badge } from "@/shared/components/Badge";
import { CONCLUDE_SESSION_EVENT, EXPORT_SESSION_EVENT } from "@/hooks/useKeyboardShortcuts";
import { cx } from "@/utils/cx";
import { WatchesPill } from "./WatchesPill";
import styles from "./Ledger.module.css";

const MODES: { mode: LedgerMode; label: string }[] = [
  { mode: "summary", label: "Summary" },
  { mode: "trace", label: "Trace" },
];

function liveStatusLabel(status: string | undefined, streaming: boolean): string | null {
  if (status === "truncating") return "Compacting";
  if (status === "retrying") return "Retrying";
  if (streaming || status === "thinking" || status === "tool_use") return "Running";
  return null;
}

export function LedgerModeToggle({ sessionId }: { sessionId?: string }) {
  const dispatch = useAppDispatch();
  const current = useAppSelector(selectLedgerMode);
  const session = useAppSelector((s) => (sessionId ? s.sessions.entities[sessionId] : null));
  const streaming = useAppSelector((s) => (sessionId ? selectIsSessionStreaming(s, sessionId) : false));
  const [copied, setCopied] = useState(false);

  const handleCopy = useCallback(() => {
    if (!sessionId) return;
    navigator.clipboard
      .writeText(sessionId)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  }, [sessionId]);

  const menuItems: MenuItem[] = [
    {
      key: "copy",
      icon: <CopyIcon />,
      label: copied ? "Copied!" : "Copy Session ID",
      onClick: handleCopy,
    },
    {
      key: "export",
      icon: <DownloadIcon />,
      label: "Export Session",
      onClick: () => window.dispatchEvent(new Event(EXPORT_SESSION_EVENT)),
    },
    { type: "divider" },
    {
      key: "conclude",
      icon: <CircleCheckIcon />,
      label: "Conclude Session",
      onClick: () => window.dispatchEvent(new Event(CONCLUDE_SESSION_EVENT)),
    },
  ];

  const liveLabel = liveStatusLabel(session?.status, streaming);
  const title = session?.description || (sessionId ? `${sessionId.slice(0, 13)}\u2026` : "");

  return (
    <div className={styles.modeBar}>
      <div className={styles.sessionBarLeft}>
        {session?.project_name && (
          <>
            <span className={styles.sessionProject}>{session.project_name}</span>
            <span className={styles.sessionSlash}>/</span>
          </>
        )}
        {title && (
          <span className={styles.sessionTitle} title={title}>
            {title}
          </span>
        )}
        {liveLabel && (
          <span className={cx(styles.livePill, session?.status === "retrying" && styles.livePillWarn)}>
            <span className={styles.liveDot} />
            {liveLabel}
          </span>
        )}
        {session?.workflow_state_name && (
          <Badge variant="primary" className={styles.workflowBadge}>
            <GitBranchIcon /> {session.workflow_name ?? session.workflow_id} {"\u203A"} {session.workflow_state_name}
          </Badge>
        )}
        {sessionId && <WatchesPill sessionId={sessionId} />}
        {sessionId && (
          <DropdownMenu items={menuItems} align="end">
            <button type="button" className={styles.sessionMenuBtn} aria-label="Session actions">
              <EllipsisVerticalIcon />
            </button>
          </DropdownMenu>
        )}
      </div>

      <div className={styles.modeControls}>
        <div className={styles.seg} role="radiogroup" aria-label="Ledger view">
          {MODES.map(({ mode, label }) => (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={current === mode}
              className={cx(styles.segOption, current === mode && styles.segOn)}
              onClick={() => dispatch(setLedgerMode(mode))}
            >
              {label}
            </button>
          ))}
        </div>
        <kbd className={styles.kbd}>⌘⇧T</kbd>
      </div>
    </div>
  );
}
