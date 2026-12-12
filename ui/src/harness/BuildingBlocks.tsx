import { BlocksIcon, FileCodeIcon, PanelLeftCloseIcon, PanelLeftOpenIcon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { selectHarnessView, setHarnessView, type HarnessView } from "@/store/catalogSlice";
import { toggleSubSidebar } from "@/store/uiSlice";
import { IconButton } from "@/shared/components/IconButton";
import { cx } from "@/utils/cx";
import { HarnessExplorer } from "./HarnessExplorer";
import { HarnessFileViewer } from "./HarnessFileViewer";
import { CatalogSidebar } from "./catalog/CatalogSidebar";
import { BlockViewer } from "./catalog/BlockViewer";
import styles from "./catalog/Catalog.module.css";

const TABS: { view: HarnessView; label: string; icon: React.ReactNode }[] = [
  { view: "catalog", label: "Building Blocks", icon: <BlocksIcon /> },
  { view: "source", label: "Harness Source Code", icon: <FileCodeIcon /> },
];

interface LayoutClasses {
  container: string;
  sidebar: string;
  mainContent: string;
}

interface BuildingBlocksProps {
  layout: LayoutClasses;
  sidebarCollapsed?: boolean;
}

export function BuildingBlocks({ layout, sidebarCollapsed = false }: BuildingBlocksProps) {
  const dispatch = useAppDispatch();
  const view = useAppSelector(selectHarnessView);

  return (
    <div className={styles.workspace}>
      <div className={styles.tabBar} role="tablist" aria-label="Harness views">
        {TABS.map((t) => (
          <button
            key={t.view}
            role="tab"
            aria-selected={view === t.view}
            className={cx(styles.tab, view === t.view && styles.tabActive)}
            onClick={() => dispatch(setHarnessView(t.view))}
            data-view={t.view}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
        <div className={styles.tabBarSpacer} />
        <IconButton
          icon={sidebarCollapsed ? <PanelLeftOpenIcon /> : <PanelLeftCloseIcon />}
          tooltip={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
          onClick={() => dispatch(toggleSubSidebar("harness"))}
        />
      </div>
      <div className={cx(styles.tabBody, !sidebarCollapsed && layout.container)} role="tabpanel">
        {!sidebarCollapsed && (
          <div className={layout.sidebar}>
            {view === "catalog" ? <CatalogSidebar /> : <HarnessExplorer />}
          </div>
        )}
        <div className={layout.mainContent}>
          {view === "catalog" ? <BlockViewer /> : <HarnessFileViewer />}
        </div>
      </div>
    </div>
  );
}
