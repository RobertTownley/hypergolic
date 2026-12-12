import { Tooltip } from "@/shared/components/Tooltip";
import { Trash2Icon } from "lucide-react";
import { useAppSelector } from "@/store";
import type { Session } from "@/types/api";
import { modelLabel, selectDefaultRole, selectModels } from "@/store/uiSlice";
import { StatusIndicator } from "@/shared/components/StatusIndicator";
import { cx } from "@/utils/cx";
import styles from "./SessionCard.module.css";

function formatRelativeTime(updatedAt: string): string {
  const date = new Date(updatedAt);
  const diffMs = Date.now() - date.getTime();

  if (Number.isNaN(diffMs) || diffMs < 0) return "just now";

  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  if (diffMins < 1) return "just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

interface SessionCardProps {
  session: Session;
  isActive: boolean;
  pulse?: boolean;
  hasActiveChildren?: boolean;
  showProjectName?: boolean;
  onSelect: () => void;
  onDelete: (e: React.MouseEvent) => void;
}

export function SessionCard({
  session,
  isActive,
  pulse,
  hasActiveChildren,
  showProjectName = false,
  onSelect,
  onDelete,
}: SessionCardProps) {
  const models = useAppSelector(selectModels);
  const defaultRole = useAppSelector(selectDefaultRole) ?? "generalist";
  const clientMessageCount = useAppSelector(
    (s) => s.messages.bySessionId[session.id]?.length ?? 0,
  );
  const messageCount = Math.max(session.message_count, clientMessageCount);
  const timeStr = formatRelativeTime(session.updated_at);
  const idSuffix = session.id.slice(-4);
  const fallbackLabel = session.project_name
    ? `${session.project_name} - \u2026${idSuffix}`
    : session.id.slice(0, 8);
  const label = session.description ?? fallbackLabel;

  return (
    <button
      className={cx(
        styles.sessionCard,
        isActive && styles.sessionCardActive,
        pulse && styles.sessionCardPulse,
      )}
      onClick={onSelect}
    >
      <div className={styles.cardIndicator}>
        <StatusIndicator status={session.status} hasActiveChildren={hasActiveChildren} />
      </div>
      <div className={styles.cardContent}>
        <div className={styles.cardTopRow}>
          <span className={styles.cardDescription}>{label}</span>
          {!isActive && (
            <Tooltip title="Delete session">
              <span
                className={styles.cardDeleteBtn}
                onClick={onDelete}
                role="button"
                tabIndex={0}
              >
                <Trash2Icon />
              </span>
            </Tooltip>
          )}
        </div>
        <div className={styles.cardMetaRow}>
          <span className={styles.cardModel}>{modelLabel(models, session.model)}</span>
          <span className={styles.metaDot}>·</span>
          <span className={styles.cardMessages}>{messageCount} msgs</span>
          <span className={styles.metaDot}>·</span>
          <span className={styles.cardTime}>{timeStr}</span>
        </div>
        {(showProjectName
          || session.role !== defaultRole
          || session.workflow_state_name
          || (session.staged_event_count ?? 0) > 0
          || (session.active_watch_count ?? 0) > 0) && (
          <div className={styles.cardTagsRow}>
            {showProjectName && session.project_name && (
              <span className={styles.cardProjectName}>{session.project_name}</span>
            )}
            {(session.staged_event_count ?? 0) > 0 ? (
              <span className={styles.cardEventBadge}>
                {session.staged_event_count} {session.staged_event_count === 1 ? "event" : "events"}
              </span>
            ) : (
              (session.active_watch_count ?? 0) > 0 && (
                <span className={styles.cardWatchLabel}>Watching</span>
              )
            )}
            {session.role !== defaultRole && (
              <span className={styles.cardRole}>{session.role}</span>
            )}
            {session.workflow_state_name && (
              <span className={styles.cardWorkflowLabel}>
                {session.workflow_name ?? session.workflow_id} {"\u203A"} {session.workflow_state_name}
              </span>
            )}
          </div>
        )}
      </div>
    </button>
  );
}
