import { openReview } from "@/store/reviewSlice";
import { loadDiff, stageFiles, unstageFiles, discardFiles } from "@/store/workspaceThunks";
import type { DiffMode } from "@/types/api";
import type { VersionControlState } from "@/git/VersionControl/useVersionControl";
import { StagedSection } from "@/git/VersionControl/StagedSection";
import { ChangesSection } from "@/git/VersionControl/ChangesSection";
import { AllChangesSection } from "@/git/VersionControl/AllChangesSection";
import styles from "./GitWorkspaceView.module.css";

interface ChangedFilesTrayProps {
  vc: VersionControlState;
  effectiveMode: DiffMode;
  activeSessionId: string | null;
  baseBranch: string | null;
}

export function ChangedFilesTray({
  vc,
  effectiveMode,
  activeSessionId,
  baseBranch,
}: ChangedFilesTrayProps) {
  const {
    status,
    expandedDirs,
    toggleDir,
    stagedTree,
    unstagedTree,
    allChangesTree,
    hasStagedFiles,
    hasUnstagedFiles,
    hasUntracked,
    repoScope,
    dispatch,
  } = vc;

  if (!status) return null;

  return (
    <div className={styles.tray}>
      <div className={styles.trayBody}>
        {effectiveMode === "all" ? (
          allChangesTree && (
            <AllChangesSection
              allChanges={status.all_changes}
              allChangesTree={allChangesTree}
              baseBranch={baseBranch}
              expandedDirs={expandedDirs}
              toggleDir={toggleDir}
              onSelectFile={(path) => {
                if (activeSessionId) {
                  dispatch(loadDiff({ sessionId: activeSessionId, path, staged: false }));
                }
              }}
            />
          )
        ) : (
          <>
            {hasStagedFiles && stagedTree && (
              <StagedSection
                stagedFiles={status.staged}
                stagedTree={stagedTree}
                expandedDirs={expandedDirs}
                toggleDir={toggleDir}
                onSelectFile={(path) => {
                  if (activeSessionId) {
                    dispatch(loadDiff({ sessionId: activeSessionId, path, staged: true }));
                  }
                }}
                onUnstageFile={(path) => {
                  if (activeSessionId) {
                    dispatch(unstageFiles({ sessionId: activeSessionId, paths: [path] }));
                  }
                }}
                onUnstageAll={() => {
                  if (activeSessionId) {
                    dispatch(
                      unstageFiles({
                        sessionId: activeSessionId,
                        paths: status.staged.map((f) => f.path),
                      }),
                    );
                  }
                }}
              />
            )}

            {(hasUnstagedFiles || hasUntracked) && unstagedTree && (
              <ChangesSection
                unstagedFiles={status.unstaged}
                untrackedFiles={status.untracked}
                unstagedTree={unstagedTree}
                expandedDirs={expandedDirs}
                toggleDir={toggleDir}
                onSelectFile={(path) => {
                  if (activeSessionId) {
                    dispatch(loadDiff({ sessionId: activeSessionId, path, staged: false }));
                  }
                }}
                onStageFile={(path) => {
                  if (activeSessionId) {
                    dispatch(stageFiles({ sessionId: activeSessionId, paths: [path] }));
                  }
                }}
                onDiscardFile={(path) => {
                  if (activeSessionId) {
                    dispatch(discardFiles({ sessionId: activeSessionId, paths: [path] }));
                  }
                }}
                onStageAll={(paths) => {
                  if (activeSessionId) {
                    dispatch(stageFiles({ sessionId: activeSessionId, paths }));
                  }
                }}
                onDiscardAll={() => {
                  if (activeSessionId) {
                    dispatch(
                      discardFiles({
                        sessionId: activeSessionId,
                        paths: status.unstaged.map((f) => f.path),
                      }),
                    );
                  }
                }}
              />
            )}
          </>
        )}
      </div>

      {repoScope === "app" && baseBranch && activeSessionId && (
        <div className={styles.trayFooter}>
          <button
            type="button"
            className={styles.reviewLink}
            onClick={() => dispatch(openReview({ sessionId: activeSessionId }))}
          >
            Open full review ↗
          </button>
        </div>
      )}
    </div>
  );
}
