import { CheckIcon, ChevronDownIcon, ChevronRightIcon, FileDiffIcon, HistoryIcon, RotateCwIcon } from "lucide-react";
import type { DiffMode, GitStatusResponse, RepoScope } from "@/types/api";
import type { GitViewMode } from "@/store/uiSlice";
import { BranchSelect, IconButton } from "@/shared/components";
import { cx } from "@/utils/cx";
import styles from "./GitWorkspaceView.module.css";

interface GitHeaderProps {
  status: GitStatusResponse | null;
  branches: string[];
  checkoutLoading: boolean;
  onCheckout: (branch: string) => void;
  onCreateBranch: (name: string) => void;
  onRefresh: () => void;
  onOpenReview?: () => void;
  repoScope: RepoScope;
  onSetRepoScope: (scope: RepoScope) => void;
  availableRepos: Record<RepoScope, boolean> | null;
  diffMode: DiffMode;
  onSetDiffMode: (mode: DiffMode) => void;
  showDiffModeToggle: boolean;
  tab: GitViewMode;
  onSelectTab: (tab: GitViewMode) => void;
  changeCount: number;
  trayOpen: boolean;
  onToggleTray: () => void;
}

const REPO_OPTIONS: { scope: RepoScope; label: string }[] = [
  { scope: "app", label: "App" },
  { scope: "harness", label: "Harness" },
];

export function GitHeader({
  status,
  branches,
  checkoutLoading,
  onCheckout,
  onCreateBranch,
  onRefresh,
  onOpenReview,
  repoScope,
  onSetRepoScope,
  availableRepos,
  diffMode,
  onSetDiffMode,
  showDiffModeToggle,
  tab,
  onSelectTab,
  changeCount,
  trayOpen,
  onToggleTray,
}: GitHeaderProps) {
  return (
    <div className={styles.headerWrap}>
      <div className={styles.topRow}>
        <div className={styles.branchGroup}>
          {status ? (
            repoScope === "app" ? (
              <BranchSelect
                branches={branches}
                value={status.branch}
                onSelect={onCheckout}
                onCreate={onCreateBranch}
                loading={checkoutLoading}
                inline
              />
            ) : (
              <span className={styles.branchName}>{status.branch}</span>
            )
          ) : (
            <span className={styles.branchPlaceholder}>Source Control</span>
          )}
          {status && (status.ahead > 0 || status.behind > 0) && (
            <span className={styles.aheadBehind}>
              {status.ahead > 0 && <span className={styles.ahead}>↑{status.ahead}</span>}
              {status.behind > 0 && <span className={styles.behind}>↓{status.behind}</span>}
            </span>
          )}
          {status && (
            changeCount === 0 ? (
              <span className={styles.cleanPill}>
                <CheckIcon /> Clean
              </span>
            ) : (
              <button
                type="button"
                className={styles.dirtyPill}
                onClick={onToggleTray}
                aria-expanded={trayOpen}
              >
                {trayOpen ? <ChevronDownIcon /> : <ChevronRightIcon />}
                {changeCount} changed
              </button>
            )
          )}
        </div>

        <div className={styles.topActions}>
          {status && (
            <div className={styles.segGroup} role="group" aria-label="Repository scope">
              {REPO_OPTIONS.map(({ scope, label }) => {
                const enabled = scope === "app" || !!availableRepos?.[scope];
                return (
                  <button
                    key={scope}
                    type="button"
                    aria-pressed={repoScope === scope}
                    disabled={!enabled}
                    title={enabled ? undefined : `This session has no ${scope} repo`}
                    className={cx(
                      styles.segBtn,
                      repoScope === scope && styles.segBtnActive,
                    )}
                    onClick={() => onSetRepoScope(scope)}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          )}
          {onOpenReview && (
            <IconButton
              size="medium"
              icon={<FileDiffIcon />}
              onClick={onOpenReview}
              tooltip="Review vs base"
            />
          )}
          <IconButton size="medium" icon={<RotateCwIcon />} onClick={onRefresh} tooltip="Refresh" />
        </div>
      </div>

      <div className={styles.tabBar} role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "history"}
          className={tab === "history" ? styles.tabActive : styles.tab}
          onClick={() => onSelectTab("history")}
        >
          <HistoryIcon /> History
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "diff"}
          className={tab === "diff" ? styles.tabActive : styles.tab}
          onClick={() => onSelectTab("diff")}
        >
          <FileDiffIcon /> Diff
          {changeCount > 0 && (
            <span className={styles.tabCount} aria-hidden="true">
              {changeCount}
            </span>
          )}
        </button>

        {status && showDiffModeToggle && (
          <div className={styles.modeToggleWrap}>
            <div className={styles.segGroup} role="group" aria-label="Diff mode">
              <button
                type="button"
                aria-pressed={diffMode === "all"}
                className={cx(styles.segBtn, diffMode === "all" && styles.segBtnActive)}
                onClick={() => onSetDiffMode("all")}
              >
                All
              </button>
              <button
                type="button"
                aria-pressed={diffMode === "uncommitted"}
                className={cx(styles.segBtn, diffMode === "uncommitted" && styles.segBtnActive)}
                onClick={() => onSetDiffMode("uncommitted")}
              >
                Uncommitted
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
