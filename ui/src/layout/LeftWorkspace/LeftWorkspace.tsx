import { useRef, useState, useEffect } from "react";
import { PanelLeftOpenIcon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { selectActiveSessionId } from "@/store/selectors";
import { selectSubSidebarCollapsed, toggleSubSidebar, type LeftTab } from "@/store/uiSlice";
import { useAttachSelection } from "@/hooks/useAttachSelection";
import { LeftSidebar } from "@/layout/LeftSidebar";
import { GitWorkspaceView } from "@/git/GitWorkspaceView";
import { FileViewer } from "@/files/FileViewer";
import { ProjectsPanel } from "@/projects/ProjectsPanel";
import { AnalyticsPanel } from "@/analytics";
import { DocsViewer } from "@/docs/DocsViewer";
import { ChatView } from "@/chat/ChatView";
import { RightSidebar } from "@/layout/RightSidebar";
import { BuildingBlocks } from "@/harness/BuildingBlocks";
import { IconButton } from "@/shared/components/IconButton";
import { cx } from "@/utils/cx";
import styles from "./LeftWorkspace.module.css";

function GitMainContent() {
  return <GitWorkspaceView />;
}

function FilesMainContent() {
  const handleAttachSelection = useAttachSelection();
  return <FileViewer onAttachSelection={handleAttachSelection} />;
}

function CompactChatContent() {
  const activeSessionId = useAppSelector((s) => s.sessions.activeSessionId);
  if (!activeSessionId) return null;
  return <ChatView sessionId={activeSessionId} />;
}

function FullWidthContent({ leftTab }: { leftTab: string }) {
  if (leftTab === "chat") return <CompactChatContent />;
  if (leftTab === "sessions") return <RightSidebar />;
  if (leftTab === "projects") return <ProjectsPanel />;
  if (leftTab === "analytics") return <AnalyticsPanel />;
  return null;
}

function MainContent({ leftTab, hasSession }: { leftTab: string; hasSession: boolean }) {
  if (!hasSession && (leftTab === "git" || leftTab === "files" || leftTab === "help")) {
    return null;
  }
  switch (leftTab) {
    case "git":
      return <GitMainContent />;
    case "files":
      return <FilesMainContent />;
    case "help":
      return <DocsViewer />;
    default:
      return null;
  }
}

function HarnessContent({ stacked, sidebarCollapsed }: { stacked: boolean; sidebarCollapsed: boolean }) {
  return (
    <BuildingBlocks
      layout={{
        container: stacked ? styles.stacked : "",
        sidebar: stacked ? styles.sidebarStacked : styles.sidebar,
        mainContent: styles.mainContent,
      }}
      sidebarCollapsed={sidebarCollapsed}
    />
  );
}

const FULL_WIDTH_TABS = new Set(["chat", "sessions", "projects", "analytics"]);
const COLLAPSIBLE_SUB_TABS = new Set<LeftTab>(["files", "help"]);

const STACK_THRESHOLD = 580;

function useStackedLayout() {
  const ref = useRef<HTMLDivElement>(null);
  const [stacked, setStacked] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setStacked(entry.contentRect.width < STACK_THRESHOLD);
      }
    });

    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return { ref, stacked };
}

interface LeftWorkspaceProps {
  width?: number | null;
}

export function LeftWorkspace({ width = null }: LeftWorkspaceProps) {
  const dispatch = useAppDispatch();
  const leftTab = useAppSelector((s) => s.ui.leftTab);
  const activeSessionId = useAppSelector(selectActiveSessionId);
  const subSidebarCollapsed = useAppSelector((s) => selectSubSidebarCollapsed(s, leftTab));
  const { ref, stacked } = useStackedLayout();
  const hasSession = activeSessionId !== null;
  const widthStyle = width !== null ? { width } : undefined;
  const baseClass = cx(styles.container, width !== null && styles.sized);

  if (leftTab === "harness") {
    return (
      <div ref={ref} className={baseClass} style={widthStyle}>
        <HarnessContent stacked={stacked} sidebarCollapsed={subSidebarCollapsed} />
      </div>
    );
  }

  if (FULL_WIDTH_TABS.has(leftTab) || leftTab === "git") {
    return (
      <div ref={ref} className={baseClass} style={widthStyle}>
        <div className={styles.mainContent}>
          {leftTab === "git" ? (
            <MainContent leftTab="git" hasSession={hasSession} />
          ) : (
            <FullWidthContent leftTab={leftTab} />
          )}
        </div>
      </div>
    );
  }

  const canCollapseSub = hasSession && COLLAPSIBLE_SUB_TABS.has(leftTab);
  const hideSubSidebar = canCollapseSub && subSidebarCollapsed;
  const containerClass = stacked && !hideSubSidebar ? cx(baseClass, styles.stacked) : baseClass;

  return (
    <div ref={ref} className={containerClass} style={widthStyle}>
      {hideSubSidebar ? (
        <div className={styles.collapsedRail}>
          <IconButton
            icon={<PanelLeftOpenIcon />}
            tooltip={leftTab === "files" ? "Show file tree" : "Show docs navigation"}
            onClick={() => dispatch(toggleSubSidebar(leftTab))}
          />
        </div>
      ) : (
        <div className={stacked ? styles.sidebarStacked : styles.sidebar}>
          <LeftSidebar />
        </div>
      )}
      <div className={styles.mainContent}>
        <MainContent leftTab={leftTab} hasSession={hasSession} />
      </div>
    </div>
  );
}
