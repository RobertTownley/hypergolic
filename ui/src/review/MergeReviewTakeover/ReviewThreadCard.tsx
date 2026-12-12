import { useMemo, useState } from "react";
import {
  ChevronDownIcon,
  ChevronRightIcon,
  ExternalLinkIcon,
  MessageSquareIcon,
} from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { setActiveSession } from "@/store/sessionsSlice";
import type { StreamingBlock } from "@/store/messagesSlice";
import type { Message } from "@/types/api";
import type { ReviewThread } from "@/api/reviewQuestions";
import { MarkdownContent } from "@/chat/MarkdownContent";
import { Spinner } from "@/shared/components";
import {
  findLiveAssistantText,
  findPersistedTurnError,
  findUnansweredQuestion,
  hasInterruptedTurnMarker,
  sliceMessagesAfterQuestion,
} from "./reviewThreadMessages";
import styles from "./MergeReviewTakeover.module.css";

const EMPTY_BLOCKS: StreamingBlock[] = [];
const EMPTY_MESSAGES: Message[] = [];

interface ReviewThreadCardProps {
  thread: ReviewThread;
  inline?: boolean;
  onAskFollowup: (threadId: string, question: string) => Promise<void>;
  onAddComment: (threadId: string, text: string) => Promise<void>;
  onRemoveComment: (threadId: string, commentId: string) => Promise<void>;
}

function formatLocation(thread: ReviewThread, inline: boolean): string {
  if (!thread.path) return "General question";
  if (inline && thread.line !== null) {
    return thread.side === "old" ? `Line ${thread.line} (removed)` : `Line ${thread.line}`;
  }
  const base = thread.line !== null ? `${thread.path}:${thread.line}` : thread.path;
  return thread.side === "old" ? `${base} (removed)` : base;
}

export function ReviewThreadCard({
  thread,
  inline = false,
  onAskFollowup,
  onAddComment,
  onRemoveComment,
}: ReviewThreadCardProps) {
  const dispatch = useAppDispatch();
  const childId = thread.child_session_id;
  const childStatus = useAppSelector((s) => s.sessions.entities[childId]?.status);
  const isStreaming = useAppSelector((s) => !!s.messages.streamingSessions[childId]);
  const streamingBlocks = useAppSelector(
    (s) => s.messages.streamingBlocksBySessionId[childId] ?? EMPTY_BLOCKS,
  );
  const sessionMessages = useAppSelector(
    (s) => s.messages.bySessionId[childId] ?? EMPTY_MESSAGES,
  );
  const sessionError = useAppSelector((s) => s.messages.errorBySessionId[childId]);

  const [collapsed, setCollapsed] = useState(false);
  const [replyOpen, setReplyOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const unansweredQuestion = useMemo(
    () => findUnansweredQuestion(thread.items),
    [thread.items],
  );

  const awaitingAnswer = unansweredQuestion !== null;

  const isBusy =
    isStreaming ||
    streamingBlocks.length > 0 ||
    childStatus === "thinking" ||
    childStatus === "streaming" ||
    childStatus === "tool_use" ||
    childStatus === "retrying" ||
    childStatus === "truncating";

  const childSettled =
    childStatus === "idle" ||
    childStatus === "error" ||
    childStatus === "interrupted" ||
    childStatus === "concluded";

  const messagesAfterQuestion = useMemo(() => {
    if (!unansweredQuestion) return EMPTY_MESSAGES;
    return sliceMessagesAfterQuestion(sessionMessages, unansweredQuestion, thread.items);
  }, [unansweredQuestion, sessionMessages, thread.items]);

  const liveAnswerText = useMemo(() => {
    if (!unansweredQuestion) return "";
    const deltaText = streamingBlocks
      .filter((b) => b.type === "text" && b.text)
      .map((b) => b.text!)
      .join("");
    if (deltaText.trim()) return deltaText;
    return findLiveAssistantText(messagesAfterQuestion, isBusy);
  }, [unansweredQuestion, streamingBlocks, messagesAfterQuestion, isBusy]);

  const persistedError = useMemo(
    () => findPersistedTurnError(messagesAfterQuestion),
    [messagesAfterQuestion],
  );

  const wasInterrupted = useMemo(
    () => hasInterruptedTurnMarker(messagesAfterQuestion),
    [messagesAfterQuestion],
  );

  const hasTerminalFailure = Boolean(persistedError || sessionError || wasInterrupted);

  const activityLabel = useMemo(() => {
    if (!isBusy && !(awaitingAnswer && !liveAnswerText && !hasTerminalFailure && !childSettled)) {
      return null;
    }
    if (
      streamingBlocks.some((b) => b.type === "tool_call" || b.type === "tool_use") ||
      childStatus === "tool_use"
    ) {
      return "Running command in candidate sandbox…";
    }
    if (liveAnswerText) return isBusy ? "Responding…" : null;
    return "Thinking…";
  }, [
    isBusy,
    awaitingAnswer,
    liveAnswerText,
    hasTerminalFailure,
    childSettled,
    streamingBlocks,
    childStatus,
  ]);

  const errorBanner = useMemo(() => {
    if (actionError) return actionError;
    if (!awaitingAnswer || isBusy) return null;
    if (persistedError) return persistedError;
    if (sessionError) return sessionError;
    if (!liveAnswerText) {
      if (childStatus === "error") return "Agent failed to answer this question.";
      if (childStatus === "interrupted" || wasInterrupted) {
        return "Question was interrupted.";
      }
    }
    return null;
  }, [
    actionError,
    awaitingAnswer,
    isBusy,
    persistedError,
    sessionError,
    liveAnswerText,
    childStatus,
    wasInterrupted,
  ]);

  const handleAsk = async () => {
    const text = draft.trim();
    if (!text || submitting || isBusy) return;
    setSubmitting(true);
    setActionError(null);
    try {
      await onAskFollowup(thread.id, text);
      setDraft("");
      setReplyOpen(false);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to ask follow-up question");
    } finally {
      setSubmitting(false);
    }
  };

  const handleComment = async () => {
    const text = draft.trim();
    if (!text || submitting) return;
    setSubmitting(true);
    setActionError(null);
    try {
      await onAddComment(thread.id, text);
      setDraft("");
      setReplyOpen(false);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to add comment");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteComment = async (commentId: string) => {
    setActionError(null);
    try {
      await onRemoveComment(thread.id, commentId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to remove comment");
    }
  };

  return (
    <div className={`${styles.threadCard} ${isBusy ? styles.threadCardLive : ""}`}>
      <div className={styles.threadHeader}>
        <button
          type="button"
          className={styles.threadToggle}
          onClick={() => setCollapsed((v) => !v)}
          aria-label={collapsed ? "Expand thread" : "Collapse thread"}
        >
          {collapsed ? <ChevronRightIcon size={14} /> : <ChevronDownIcon size={14} />}
          <MessageSquareIcon size={13} className={styles.threadIcon} />
          <span className={styles.threadLoc}>{formatLocation(thread, inline)}</span>
        </button>
        {activityLabel && (
          <span className={styles.threadActivityPill}>
            <Spinner size="small" />
            <span>{activityLabel}</span>
          </span>
        )}
        <div className={styles.spacer} />
        <button
          type="button"
          className={styles.threadSessionLink}
          onClick={() => dispatch(setActiveSession(childId))}
          title="Open child session transcript"
        >
          <span>Session</span>
          <ExternalLinkIcon size={11} />
        </button>
      </div>

      {!collapsed && (
        <>
          <div className={styles.threadItems}>
            {thread.items.map((item) => {
              if (item.kind === "question") {
                return (
                  <div key={item.id} className={styles.threadEntry}>
                    <div className={styles.threadEntryMeta}>
                      <span className={styles.threadAuthorYou}>You</span>
                      <span className={styles.threadMetaSubtle}>asked</span>
                    </div>
                    <div className={styles.threadQuestionText}>{item.text}</div>
                  </div>
                );
              }
              if (item.kind === "answer") {
                return (
                  <div key={item.id} className={`${styles.threadEntry} ${styles.threadEntryAgent}`}>
                    <div className={styles.threadEntryMeta}>
                      <span className={styles.threadAuthorAgent}>Agent</span>
                    </div>
                    <div className={styles.threadMarkdown}>
                      <MarkdownContent text={item.text} />
                    </div>
                  </div>
                );
              }
              return (
                <div key={item.id} className={`${styles.threadEntry} ${styles.threadEntryComment}`}>
                  <div className={styles.threadEntryMeta}>
                    <span className={styles.threadAuthorYou}>You</span>
                    <span className={styles.threadQueuedBadge}>Queued comment</span>
                    <div className={styles.spacer} />
                    <button
                      type="button"
                      className={styles.commentDelete}
                      onClick={() => void handleDeleteComment(item.id)}
                      title="Delete comment"
                    >
                      ✕
                    </button>
                  </div>
                  <div className={styles.threadQuestionText}>{item.text}</div>
                </div>
              );
            })}

            {awaitingAnswer && liveAnswerText && (
              <div className={`${styles.threadEntry} ${styles.threadEntryAgent}`}>
                <div className={styles.threadEntryMeta}>
                  <span className={styles.threadAuthorAgent}>Agent</span>
                </div>
                <div className={styles.threadMarkdown}>
                  <MarkdownContent text={liveAnswerText} />
                </div>
              </div>
            )}

            {errorBanner && (
              <div className={styles.threadError}>{errorBanner}</div>
            )}
          </div>

          <div className={styles.threadFooter}>
            {!replyOpen ? (
              <button
                type="button"
                className={styles.threadReplyTrigger}
                onClick={() => setReplyOpen(true)}
              >
                Reply or add comment…
              </button>
            ) : (
              <div className={styles.threadReplyBox}>
                <textarea
                  className={styles.commentTextarea}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder="Ask a follow-up or leave a review comment…"
                  autoFocus
                  rows={2}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && draft.trim()) {
                      e.preventDefault();
                      if (e.shiftKey) {
                        void handleAsk();
                      } else {
                        void handleComment();
                      }
                    }
                    if (e.key === "Escape") {
                      e.preventDefault();
                      setReplyOpen(false);
                    }
                  }}
                />
                <div className={styles.commentEditorActions}>
                  <button
                    type="button"
                    className={styles.smallBtn}
                    onClick={() => setReplyOpen(false)}
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    className={`${styles.smallBtn} ${styles.smallBtnAsk}`}
                    disabled={!draft.trim() || submitting || isBusy}
                    onClick={() => void handleAsk()}
                  >
                    Ask
                  </button>
                  <button
                    type="button"
                    className={`${styles.smallBtn} ${styles.smallBtnPrimary}`}
                    disabled={!draft.trim() || submitting}
                    onClick={() => void handleComment()}
                  >
                    Add comment
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
