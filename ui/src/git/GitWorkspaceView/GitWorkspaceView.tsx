import { useEffect, useState } from "react";
import { useOnChange } from "@/hooks/useOnChange";
import { useAttachSelection } from "@/hooks/useAttachSelection";
import { useAppDispatch, useAppSelector } from "@/store";
import {
  selectActiveSession,
  selectActiveSessionId,
  selectDiffLoading,
  selectSelectedDiff,
} from "@/store/selectors";
import { openReview } from "@/store/reviewSlice";
import { setGitView, type GitViewMode } from "@/store/uiSlice";
import { clearDiff, clearError } from "@/store/workspaceSlice";
import { Panel } from "@/shared/components/Panel";
import { DiffViewer } from "@/files/DiffViewer";
import { GitLogList } from "@/git/GitLog";
import { StatusMessages } from "@/git/VersionControl/StatusMessages";
import { useVersionControl } from "@/git/VersionControl/useVersionControl";
import { GitHeader } from "./GitHeader";
import { ChangedFilesTray } from "./ChangedFilesTray";
import { InlineChanges } from "./InlineChanges";
import styles from "./GitWorkspaceView.module.css";

export function GitWorkspaceView() {
  const dispatch = useAppDispatch();
  const vc = useVersionControl();
  const handleAttachSelection = useAttachSelection();
  const activeSessionId = useAppSelector(selectActiveSessionId);
  const baseBranch = useAppSelector(selectActiveSession)?.base_branch ?? null;
  const selectedDiff = useAppSelector(selectSelectedDiff);
  const diffLoading = useAppSelector(selectDiffLoading);
  const hasSelectedDiff = selectedDiff !== null || diffLoading;

  const showDiffModeToggle =
    vc.repoScope === "harness" || (vc.repoScope === "app" && !!baseBranch);
  const mode = showDiffModeToggle ? vc.diffMode : "uncommitted";
  const uncommittedCount = vc.status
    ? vc.status.staged.length + vc.status.unstaged.length + vc.status.untracked.length
    : 0;
  const changeCount = mode === "all"
    ? (vc.status?.all_changes?.length ?? 0)
    : uncommittedCount;
  const hasChanges = changeCount > 0;

  const autoTab: GitViewMode = hasChanges || hasSelectedDiff ? "diff" : "history";
  const [tab, setTab] = useState<GitViewMode>(autoTab);
  const [trayOpen, setTrayOpen] = useState<boolean>(hasChanges);

  useOnChange(hasChanges, () => {
    setTab(hasChanges || hasSelectedDiff ? "diff" : "history");
    setTrayOpen(hasChanges);
  });

  useOnChange(hasSelectedDiff, () => {
    if (hasSelectedDiff) setTab("diff");
  });

  useEffect(() => {
    dispatch(setGitView(tab));
  }, [dispatch, tab]);

  const handleSelectTab = (next: GitViewMode) => {
    setTab(next);
    if (next === "history") {
      setTrayOpen(false);
      if (hasSelectedDiff) dispatch(clearDiff());
    } else if (hasChanges) {
      setTrayOpen(true);
    }
  };

  const showTray = hasChanges && trayOpen;

  return (
    <Panel>
      <GitHeader
        status={vc.status}
        branches={vc.branches}
        checkoutLoading={vc.checkoutLoading}
        onCheckout={vc.handleCheckout}
        onCreateBranch={vc.handleCreateBranch}
        onRefresh={vc.refresh}
        onOpenReview={
          vc.repoScope === "app" && baseBranch && activeSessionId
            ? () => dispatch(openReview({ sessionId: activeSessionId }))
            : undefined
        }
        repoScope={vc.repoScope}
        onSetRepoScope={vc.onSetRepoScope}
        availableRepos={vc.availableRepos}
        diffMode={vc.diffMode}
        onSetDiffMode={vc.onSetDiffMode}
        showDiffModeToggle={showDiffModeToggle}
        tab={tab}
        onSelectTab={handleSelectTab}
        changeCount={changeCount}
        trayOpen={trayOpen}
        onToggleTray={() => setTrayOpen((open) => !open)}
      />

      {showTray && (
        <ChangedFilesTray
          vc={vc}
          effectiveMode={mode}
          activeSessionId={activeSessionId}
          baseBranch={baseBranch}
        />
      )}

      {tab === "history" ? (
        <GitLogList />
      ) : hasSelectedDiff ? (
        <div className={styles.diffViewerWrap}>
          <DiffViewer onAttachSelection={handleAttachSelection} />
        </div>
      ) : (
        <InlineChanges mode={mode} />
      )}

      <StatusMessages
        error={vc.error}
        actionOutput={vc.actionOutput}
        onDismissError={() => dispatch(clearError())}
      />
    </Panel>
  );
}
