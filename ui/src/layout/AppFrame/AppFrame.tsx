import { IconBar } from "@/layout/IconBar";
import { LeftWorkspace } from "@/layout/LeftWorkspace";
import { ResizeHandle } from "@/layout/LeftWorkspace/ResizeHandle";
import { useWorkspaceWidth } from "@/layout/LeftWorkspace/useWorkspaceWidth";
import { RIGHT_SIDEBAR_WIDTH } from "@/layout/LeftWorkspace/workspaceSizing";
import { CommitDetailModal } from "@/git/CommitDetailModal";
import { FileFinder } from "@/files/FileFinder";
import { RightSidebar } from "@/layout/RightSidebar";
import { ActiveSession } from "@/ActiveSession";
import { ForkNotice } from "@/sessions/ForkNotice";
import { useAppSelector } from "@/store";
import { selectAnalyticsExpanded } from "@/store/uiSlice";
import { useAppFrame } from "./useAppFrame";
import styles from "./AppFrame.module.css";

export function AppFrame() {
  const { compact, leftPanelCollapsed, rightPanelCollapsed } = useAppFrame();
  const leftTab = useAppSelector((s) => s.ui.leftTab);
  const analyticsExpanded = useAppSelector(selectAnalyticsExpanded);
  const showLeft = !(leftPanelCollapsed && !compact);
  const workspace = useWorkspaceWidth(compact);
  const hideCenterForAnalytics = !compact && showLeft && leftTab === "analytics" && analyticsExpanded;

  return (
    <div className={styles.appContainer}>
      <div className={styles.mainContent}>
        <div className={styles.iconBarContainer}>
          <IconBar />
        </div>
        {showLeft && (
          <>
            <LeftWorkspace width={workspace.fullWidth ? null : workspace.width} />
            {!workspace.fullWidth && workspace.width !== null && (
              <ResizeHandle
                width={workspace.width}
                minWidth={workspace.minWidth}
                maxWidth={workspace.maxWidth}
                onResize={workspace.setWidth}
                onReset={workspace.resetWidth}
              />
            )}
          </>
        )}
        {!compact && (
          <>
            {!hideCenterForAnalytics && (
              <div className={styles.centerContent}>
                <ActiveSession />
              </div>
            )}
            {!rightPanelCollapsed && (
              <aside className={styles.rightSidebar} style={{ width: RIGHT_SIDEBAR_WIDTH }}>
                <RightSidebar />
              </aside>
            )}
          </>
        )}
        <CommitDetailModal />
        <FileFinder />
        <ForkNotice />
      </div>
    </div>
  );
}
