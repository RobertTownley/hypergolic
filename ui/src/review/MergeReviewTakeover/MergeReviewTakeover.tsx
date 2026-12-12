import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeftIcon, BanIcon, CheckIcon, MessageSquareIcon } from "lucide-react";
import { Spinner } from "@/shared/components";
import { DiffTotals, FileItemRow, TreeSection } from "@/git/FileTree";
import type { PendingApproval } from "@/store/messagesSlice";
import { useMergeReview } from "./useMergeReview";
import { ReviewDiff } from "./ReviewDiff";
import { ReviewThreadCard } from "./ReviewThreadCard";
import { MergeCandidateBar } from "./MergeCandidateBar";
import { MergeDescription } from "./MergeDescription";
import { useApprovalDisplayed } from "@/hooks/useApprovalDisplayed";
import styles from "./MergeReviewTakeover.module.css";

interface MergeReviewTakeoverProps {
  sessionId: string;
  approval: PendingApproval | null;
}

function splitMessage(message: string | null): [string | null, string | null] {
  if (!message) return [null, null];
  const [subject, ...rest] = message.split("\n");
  const body = rest.join("\n").trim();
  return [subject, body || null];
}

function commitLabel(mode: unknown, isMerge: boolean): string {
  if (isMerge) return "Merge commit";
  return mode === "fast-forward" ? "Fast-forward" : "Squash commit";
}

function approvalLabel(approval: PendingApproval): string {
  const branch = (approval.toolInput?.arguments as { branch?: string } | undefined)?.branch;
  return branch ? `Merge into ${branch}` : "Merge approval requested";
}

function statusLabel(status: string): string {
  switch (status) {
    case "A": return "added";
    case "D": return "deleted";
    case "R": return "renamed";
    default: return "modified";
  }
}

export function MergeReviewTakeover({ sessionId, approval }: MergeReviewTakeoverProps) {
  const {
    review,
    view,
    setView,
    repoScope,
    loading,
    error,
    files,
    fileTree,
    expandedDirs,
    toggleDir,
    selectedPath,
    selectedFile,
    viewed,
    viewedCount,
    comments,
    threads,
    diffMode,
    overallNote,
    setOverallNote,
    selectFile,
    stepFile,
    handleToggleViewed,
    handleSetDiffMode,
    handleAddComment,
    handleRemoveComment,
    handleAskQuestion,
    handleAskFollowup,
    handleAddThreadComment,
    handleRemoveThreadComment,
    handleClose,
    handleApprove,
    handleRequestChanges,
  } = useMergeReview(sessionId, approval);
  useApprovalDisplayed(sessionId, approval?.toolUseId, "merge_review");

  const diffAreaRef = useRef<HTMLDivElement>(null);

  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "j") { e.preventDefault(); stepFile(1); }
      else if (e.key === "k") { e.preventDefault(); stepFile(-1); }
      else if (e.key === "v" && selectedPath) {
        e.preventDefault();
        handleToggleViewed(selectedPath);
        stepFile(1);
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const el = diffAreaRef.current;
        if (el) {
          e.preventDefault();
          el.scrollBy({ top: e.key === "ArrowDown" ? 120 : -120 });
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        handleClose();
      }
    },
    [stepFile, selectedPath, handleToggleViewed, handleClose],
  );

  useEffect(() => {
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [handleKeyDown]);

  const totalAdds = files.reduce((n, f) => n + f.additions, 0);
  const totalDels = files.reduce((n, f) => n + f.deletions, 0);
  const commitMessage = (approval?.toolInput?.commit_message as string) ?? null;
  const [msgSubject, msgBody] = splitMessage(commitMessage);
  const description = ((approval?.toolInput?.description as string) ?? "").trim();
  const [msgExpanded, setMsgExpanded] = useState(!description);
  const [generalAskOpen, setGeneralAskOpen] = useState(false);
  const [generalQuestion, setGeneralQuestion] = useState("");
  const [askingGeneral, setAskingGeneral] = useState(false);
  const [generalAskError, setGeneralAskError] = useState<string | null>(null);

  const generalThreads = useMemo(
    () => threads.filter((t) => !t.path),
    [threads],
  );
  const threadCommentCount = useMemo(
    () =>
      threads.reduce(
        (sum, t) => sum + t.items.filter((i) => i.kind === "comment").length,
        0,
      ),
    [threads],
  );
  const totalComments = comments.length + threadCommentCount;

  const submitGeneralQuestion = useCallback(
    async (raw: string): Promise<boolean> => {
      const trimmed = raw.trim();
      if (!trimmed || askingGeneral) return false;
      setAskingGeneral(true);
      setGeneralAskError(null);
      try {
        await handleAskQuestion({ question: trimmed });
        setGeneralQuestion("");
        setGeneralAskOpen(false);
        diffAreaRef.current?.scrollTo?.({ top: 0, behavior: "smooth" });
        return true;
      } catch (err) {
        setGeneralAskError(err instanceof Error ? err.message : "Failed to ask question");
        return false;
      } finally {
        setAskingGeneral(false);
      }
    },
    [askingGeneral, handleAskQuestion],
  );

  const handleBarAsk = useCallback(async () => {
    if (overallNote.trim()) {
      const text = overallNote.trim();
      const ok = await submitGeneralQuestion(text);
      if (ok) {
        setOverallNote("");
      }
      return;
    }
    setGeneralAskOpen(true);
    diffAreaRef.current?.scrollTo?.({ top: 0, behavior: "smooth" });
  }, [overallNote, setOverallNote, submitGeneralQuestion]);

  return (
    <div className={styles.root} aria-label="Merge review">
      <div className={styles.topbar}>
        <button className={styles.backBtn} onClick={handleClose}>
          <ArrowLeftIcon /> Back to session
        </button>
        <span className={styles.pillWarn}>
          {approval ? approvalLabel(approval) : "Reviewing vs base"}
        </span>
        {repoScope === "harness" && (
          <span className={styles.branchChip}>harness repo</span>
        )}
        {review && (
          <span className={styles.branchFlow}>
            <span className={styles.branchChip}>{review.branch}</span>
            <span className={styles.arrow}>→</span>
            <span className={styles.branchChip}>{review.base_branch}</span>
          </span>
        )}
        <div className={styles.spacer} />
        {review && (
          <span className={styles.stats}>
            <span className={styles.add}>+{totalAdds}</span>{" "}
            <span className={styles.del}>−{totalDels}</span> · {files.length} files ·{" "}
            {review.commits.length} commits
          </span>
        )}
        <div className={styles.modeToggle}>
          <button
            className={diffMode === "unified" ? styles.modeOn : styles.modeOff}
            onClick={() => handleSetDiffMode("unified")}
          >
            Unified
          </button>
          <button
            className={diffMode === "split" ? styles.modeOn : styles.modeOff}
            onClick={() => handleSetDiffMode("split")}
          >
            Split
          </button>
        </div>
      </div>

      {msgSubject && (
        <div className={styles.commitMsgBar}>
          <span className={styles.commitMsgLabel}>
            {commitLabel(approval?.toolInput?.mode, !!review?.merge)}
          </span>
          <div className={styles.commitMsgContent}>
            <span className={styles.commitMsgSubject}>{msgSubject}</span>
            {msgExpanded && msgBody && (
              <pre className={styles.commitMsgBody}>{msgBody}</pre>
            )}
          </div>
          {msgBody && (
            <button
              className={styles.commitMsgToggle}
              onClick={() => setMsgExpanded((v) => !v)}
            >
              {msgExpanded ? "Hide full message" : "Show full message"}
            </button>
          )}
        </div>
      )}

      {(description || (msgSubject && !msgBody)) && <MergeDescription text={description} />}

      {review?.merge && (
        <MergeCandidateBar merge={review.merge} view={view} onViewChange={setView} />
      )}

      <div className={styles.main}>
        <div className={styles.fileRail}>
          <div className={styles.railHead}>
            <span>Files changed</span>
            <span>
              {files.length}
              <DiffTotals files={files} />
            </span>
          </div>
          <div className={styles.fileList}>
            <TreeSection
              tree={fileTree}
              depth={0}
              expandedDirs={expandedDirs}
              toggleDir={toggleDir}
              renderFile={(node, depth) => {
                const f = node.file;
                if (!f) return null;
                const fileNoteCount =
                  comments.filter((c) => c.path === f.path).length +
                  threads.filter((t) => t.path === f.path).length;
                return (
                  <FileItemRow
                    key={f.path}
                    file={f}
                    depth={depth}
                    selected={f.path === selectedPath}
                    onSelect={() => selectFile(f.path)}
                    actions={null}
                    leading={
                      <span className={styles.fileLeading}>
                        <span
                          className={`${styles.viewedDot} ${viewed[f.path] ? styles.viewedDotOn : ""}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleToggleViewed(f.path);
                          }}
                          title="Toggle viewed"
                        />
                        {fileNoteCount > 0 && (
                          <span className={styles.fileNoteBadge}>{fileNoteCount}</span>
                        )}
                      </span>
                    }
                  />
                );
              }}
            />
          </div>
          <div className={styles.railFoot}>
            {viewedCount} of {files.length} files viewed
            <div className={styles.progress}>
              <i style={{ width: files.length ? `${(viewedCount / files.length) * 100}%` : 0 }} />
            </div>
          </div>
        </div>

        <div className={styles.diffArea} ref={diffAreaRef} tabIndex={-1}>
          {(generalThreads.length > 0 || generalAskOpen || generalAskError) && (
            <div className={styles.generalThreadsSection}>
              {generalAskError && (
                <div className={styles.threadError}>{generalAskError}</div>
              )}
              {generalThreads.map((t) => (
                <ReviewThreadCard
                  key={t.id}
                  thread={t}
                  onAskFollowup={handleAskFollowup}
                  onAddComment={handleAddThreadComment}
                  onRemoveComment={handleRemoveThreadComment}
                />
              ))}
              {generalAskOpen && (
                <div className={styles.commentEditor}>
                  <textarea
                    className={styles.commentTextarea}
                    value={generalQuestion}
                    onChange={(e) => setGeneralQuestion(e.target.value)}
                    placeholder="Ask a question about this merge…"
                    autoFocus
                    rows={2}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && generalQuestion.trim()) {
                        e.preventDefault();
                        void submitGeneralQuestion(generalQuestion);
                      }
                      if (e.key === "Escape") {
                        e.preventDefault();
                        setGeneralAskOpen(false);
                      }
                    }}
                  />
                  <div className={styles.commentEditorActions}>
                    <button
                      type="button"
                      className={styles.smallBtn}
                      onClick={() => setGeneralAskOpen(false)}
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      className={`${styles.smallBtn} ${styles.smallBtnAsk}`}
                      disabled={!generalQuestion.trim() || askingGeneral}
                      onClick={() => void submitGeneralQuestion(generalQuestion)}
                    >
                      Ask
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
          {loading && (
            <div className={styles.centered}><Spinner size="large" /></div>
          )}
          {!loading && error && <div className={styles.centered}>{error}</div>}
          {!loading && !error && files.length === 0 && (
            <div className={styles.centered}>
              {review?.merge
                ? "No conflict resolutions to review"
                : `No changes vs ${review?.base_branch ?? "base"}`}
            </div>
          )}
          {!loading && selectedFile && (
            <>
              <div className={styles.fileHead}>
                <span className={styles.fileHeadPath}>
                  {selectedFile.old_path ? `${selectedFile.old_path} → ` : ""}
                  {selectedFile.path}
                </span>
                <span className={styles.statusPill}>{statusLabel(selectedFile.status)}</span>
                <span className={styles.fileHeadRight}>
                  <label className={styles.viewedLabel}>
                    <input
                      type="checkbox"
                      checked={!!viewed[selectedFile.path]}
                      onChange={() => handleToggleViewed(selectedFile.path)}
                    />
                    Viewed
                  </label>
                  <span className={styles.kbdHint}>j/k files · v viewed+next · ↑/↓ scroll · click line to comment</span>
                </span>
              </div>
              <ReviewDiff
                file={selectedFile}
                mode={diffMode}
                comments={comments}
                threads={threads}
                onAddComment={handleAddComment}
                onRemoveComment={handleRemoveComment}
                onAskQuestion={approval ? handleAskQuestion : undefined}
                onAskFollowup={handleAskFollowup}
                onAddThreadComment={handleAddThreadComment}
                onRemoveThreadComment={handleRemoveThreadComment}
              />
            </>
          )}
        </div>
      </div>

      {approval && (
        <div className={styles.actionBar}>
          {totalComments > 0 && (
            <span className={styles.commentCount}>
              {totalComments} inline comment{totalComments === 1 ? "" : "s"} queued
            </span>
          )}
          {threads.length > 0 && (
            <span className={styles.threadCount}>
              {threads.length} Q&amp;A thread{threads.length === 1 ? "" : "s"}
            </span>
          )}
          <input
            className={styles.overallInput}
            value={overallNote}
            onChange={(e) => setOverallNote(e.target.value)}
            placeholder="Overall feedback or question (optional)…"
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && overallNote.trim()) {
                e.preventDefault();
                void handleBarAsk();
              }
            }}
          />
          <button
            type="button"
            className={styles.askBarBtn}
            disabled={askingGeneral}
            onClick={() => void handleBarAsk()}
          >
            <MessageSquareIcon size={14} /> Ask
          </button>
          <div className={styles.spacer} />
          <button className={styles.dangerBtn} onClick={handleRequestChanges}>
            <BanIcon /> Request changes
          </button>
          <button className={styles.approveBtn} onClick={handleApprove}>
            <CheckIcon /> Approve merge
          </button>
        </div>
      )}
    </div>
  );
}
