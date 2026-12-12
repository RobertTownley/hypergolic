import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import { Spinner } from "@/shared/components/Spinner";
import { FolderOpenIcon, SearchIcon, SquareKanbanIcon, WrenchIcon, XIcon } from "lucide-react";
import { HARNESS_PROJECT_ID } from "@/harness/openHarnessSession";
import { useAppDispatch, useAppSelector } from "@/store";
import { addSession, setActiveSession, loadSessions } from "@/store/sessionsSlice";
import { setLeftTab } from "@/store/uiSlice";
import { selectActiveProjectId } from "@/store/selectors";
import { loadProjectBranches } from "@/store/projectsSlice";
import { useSessions } from "@/hooks/useSession";
import { isTerminal } from "@/sessions/SessionList/utils";
import { EmptyState } from "@/shared/components/EmptyState";
import { Panel, PanelHeader, PanelBody } from "@/shared/components/Panel";
import { cx } from "@/utils/cx";
import styles from "./ProjectsPanel.module.css";

export function ProjectsPanel() {
  const dispatch = useAppDispatch();
  const { ids, entities, loading } = useAppSelector((s) => s.projects);
  const sessionEntities = useAppSelector((s) => s.sessions.entities);
  const activeProjectId = useAppSelector(selectActiveProjectId);
  const { focusProject } = useSessions();
  const [query, setQuery] = useState("");
  const [focusedIndex, setFocusedIndex] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    listRef.current?.focus();
  }, []);

  const activeCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const s of Object.values(sessionEntities)) {
      if (!s || s.parent_id || isTerminal(s)) continue;
      counts[s.project_id] = (counts[s.project_id] ?? 0) + 1;
    }
    return counts;
  }, [sessionEntities]);

  const filteredIds = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ids;
    return ids.filter((id) => {
      const p = entities[id];
      return p && (p.name.toLowerCase().includes(q) || p.path.toLowerCase().includes(q));
    });
  }, [ids, entities, query]);

  const safeFocusedIndex = Math.min(focusedIndex, Math.max(0, filteredIds.length - 1));

  const selectProject = useCallback(async (projectId: string) => {
    if (focusProject(projectId)) {
      dispatch(setLeftTab("git"));
      return;
    }
    const { current, branches } = await dispatch(loadProjectBranches({ projectId })).unwrap();
    const baseBranch = current || branches[0] || "";
    if (!baseBranch) return;
    const result = await dispatch(addSession({ projectId, baseBranch }));
    if (addSession.fulfilled.match(result)) {
      const sessionId = result.payload.id;
      dispatch(setActiveSession(sessionId));
      await dispatch(loadSessions());
      dispatch(setLeftTab("git"));
    }
  }, [dispatch, focusProject]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setFocusedIndex((prev) => Math.min(prev + 1, Math.max(0, filteredIds.length - 1)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setFocusedIndex((prev) => Math.max(prev - 1, 0));
    } else if (e.key === "Enter") {
      if ((e.target as HTMLElement | null)?.closest("button")) return;
      if (filteredIds[safeFocusedIndex]) {
        e.preventDefault();
        selectProject(filteredIds[safeFocusedIndex]);
      }
    }
  };

  if (loading) {
    return (
      <Panel>
        <EmptyState><Spinner /></EmptyState>
      </Panel>
    );
  }

  return (
    <Panel
      ref={listRef}
      className={styles.panelFocus}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      style={{ outline: "none" }}
    >
      <PanelHeader icon={<SquareKanbanIcon />}>
        Projects
      </PanelHeader>

      {ids.length > 0 && (
        <div className={styles.searchWrap}>
          <div className={styles.searchBox}>
            <SearchIcon className={styles.searchIcon} />
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setFocusedIndex(0);
              }}
              placeholder="Filter projects..."
              aria-label="Filter projects"
              className={styles.searchInput}
            />
            {query && (
              <button
                type="button"
                className={styles.clearBtn}
                onClick={() => {
                  setQuery("");
                  setFocusedIndex(0);
                }}
                aria-label="Clear filter"
              >
                <XIcon />
              </button>
            )}
          </div>
        </div>
      )}

      {ids.length === 0 && (
        <EmptyState
          icon={<FolderOpenIcon style={{ fontSize: 32, color: "var(--color-border)" }} />}
          text="No projects declared"
          className={styles.emptyState}
        >
          Declare projects in your harness <code>main.py</code>.
        </EmptyState>
      )}

      <PanelBody scrollable>
        <div className={styles.projectList}>
          {filteredIds.map((id: string, index: number) => {
            const project = entities[id];
            if (!project) return null;
            const isActive = id === activeProjectId;
            const isFocused = index === safeFocusedIndex;
            const openCount = activeCounts[id] ?? 0;
            return (
              <div
                key={id}
                className={cx(
                  styles.projectRow,
                  isActive && styles.projectRowActive,
                  isFocused && styles.projectRowFocused,
                )}
                onClick={() => selectProject(id)}
                onMouseEnter={() => setFocusedIndex(index)}
              >
                <div className={styles.projectInfo}>
                  <div className={styles.projectTitleRow}>
                    <span className={styles.projectName}>
                      {id === HARNESS_PROJECT_ID && (
                        <WrenchIcon className={styles.projectIconHarness} />
                      )}
                      {project.name}
                    </span>
                    {openCount > 0 && (
                      <span className={styles.sessionCount}>
                        {openCount} active
                      </span>
                    )}
                  </div>
                  <span className={styles.projectPath}>
                    {project.path}
                  </span>
                </div>
              </div>
            );
          })}
          {ids.length > 0 && filteredIds.length === 0 && (
            <EmptyState text="No matching projects" className={styles.emptyState} />
          )}
        </div>
      </PanelBody>
    </Panel>
  );
}
