import { memo } from "react";
import { FileDiffIcon, GitCommitHorizontalIcon } from "lucide-react";
import { Chip } from "@/shared/components";
import type { GitDelta, GitDeltaFile, GitDeltaRepo } from "@/types/api";
import { cx } from "@/utils/cx";
import styles from "./items.module.css";

const MAX_INLINE_FILES = 3;

function shortName(path: string): string {
  const parts = path.split("/");
  return parts.length <= 2 ? path : parts.slice(-2).join("/");
}

function repoTotals(files: GitDeltaFile[]) {
  let added = 0;
  let deleted = 0;
  for (const f of files) {
    added += f.added;
    deleted += f.deleted;
  }
  return { added, deleted };
}

interface GitDeltaStripProps {
  delta: GitDelta;
  open?: boolean;
  onClick?: () => void;
}

/** Compact per-turn summary of /app and /harness git changes; clicks open the diff inspector. */
export const GitDeltaStrip = memo(function GitDeltaStrip({ delta, open, onClick }: GitDeltaStripProps) {
  if (delta.repos.length === 0) return null;

  return (
    <button
      type="button"
      className={cx(styles.gitDeltaStrip, open && styles.gitDeltaOpen)}
      aria-pressed={open}
      onClick={onClick}
    >
      <FileDiffIcon className={styles.gitDeltaIcon} />
      <span className={styles.gitDeltaRepos}>
        {delta.repos.map((repo) => {
          const shown = repo.files.slice(0, MAX_INLINE_FILES);
          const extra = repo.files.length - shown.length;
          const totals = repoTotals(repo.files);
          return (
            <span key={repo.repo} className={styles.gitDeltaRepo}>
              {repo.repo !== "app" && <Chip tone="tool">{repo.repo}</Chip>}
              {shown.map((f) => (
                <span key={f.path} className={styles.gitDeltaFile} title={f.path}>
                  <span className={styles.gitDeltaPath}>{shortName(f.path)}</span>
                  {f.added > 0 && <span className={styles.diffAdd}>+{f.added}</span>}
                  {f.deleted > 0 && <span className={styles.diffDel}>-{f.deleted}</span>}
                </span>
              ))}
              {extra > 0 && (
                <span className={styles.gitDeltaMore}>
                  +{extra} more
                  {totals.added > 0 && <span className={styles.diffAdd}> +{totals.added}</span>}
                  {totals.deleted > 0 && <span className={styles.diffDel}> -{totals.deleted}</span>}
                </span>
              )}
              {repo.commits?.map((c) => (
                <span key={c.sha} className={styles.gitDeltaCommit} title={`${c.sha} ${c.subject}`}>
                  <GitCommitHorizontalIcon className={styles.gitCommitIcon} />
                  <span>{c.subject}</span>
                </span>
              ))}
            </span>
          );
        })}
      </span>
    </button>
  );
});

function diffLineClass(line: string): string | undefined {
  if (line.startsWith("+++") || line.startsWith("---")) return styles.diffMetaLine;
  if (line.startsWith("+")) return styles.diffAddLine;
  if (line.startsWith("-")) return styles.diffDelLine;
  if (line.startsWith("@@")) return styles.diffHunkLine;
  if (line.startsWith("diff --git")) return styles.diffFileLine;
  return undefined;
}

function RepoDiffSection({ repo }: { repo: GitDeltaRepo }) {
  const { added, deleted } = repoTotals(repo.files);
  const label = repo.repo === "app" ? "/app" : repo.repo === "harness" ? "/harness" : repo.repo;

  return (
    <div className={styles.diffRepo}>
      <div className={styles.diffRepoHead}>
        <Chip tone="tool">{label}</Chip>
        <span className={styles.diffRepoStats}>
          {repo.files.length} {repo.files.length === 1 ? "file" : "files"}
          {added > 0 && <span className={styles.diffAdd}> +{added}</span>}
          {deleted > 0 && <span className={styles.diffDel}> -{deleted}</span>}
        </span>
      </div>

      {repo.commits && repo.commits.length > 0 && (
        <div className={styles.diffCommits}>
          {repo.commits.map((c) => (
            <div key={c.sha} className={styles.diffCommitRow}>
              <GitCommitHorizontalIcon className={styles.gitCommitIcon} />
              <span className={styles.diffCommitSha}>{c.sha}</span>
              <span className={styles.diffCommitSubject}>{c.subject}</span>
            </div>
          ))}
        </div>
      )}

      {repo.files.length > 0 && (
        <ul className={styles.diffFileList}>
          {repo.files.map((f) => (
            <li key={f.path} className={styles.diffFileRow}>
              <span className={cx(styles.diffStatus, f.status === "A" && styles.diffAdd, f.status === "D" && styles.diffDel)}>
                {f.status}
              </span>
              <span className={styles.diffFilePath}>{f.path}</span>
              <span className={styles.diffFileNums}>
                {f.binary ? "binary" : (
                  <>
                    {f.added > 0 && <span className={styles.diffAdd}>+{f.added}</span>}
                    {f.deleted > 0 && <span className={styles.diffDel}>-{f.deleted}</span>}
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}

      {repo.diff && (
        <pre className={styles.diffPre}>
          {repo.diff.split("\n").map((line, i) => (
            <span key={i} className={cx(styles.diffLine, diffLineClass(line))}>
              {line}
              {"\n"}
            </span>
          ))}
        </pre>
      )}
      {repo.diff_truncated && (
        <div className={styles.diffTruncated}>Diff truncated to first 24 KB.</div>
      )}
    </div>
  );
}

/** Full per-repo file list + color-coded unified diff, rendered inside the Inspector. */
export const GitDeltaDiff = memo(function GitDeltaDiff({ delta }: { delta: GitDelta }) {
  return (
    <div className={styles.diffStack}>
      {delta.repos.map((repo) => (
        <RepoDiffSection key={repo.repo} repo={repo} />
      ))}
    </div>
  );
});
