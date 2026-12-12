import { useState, type ReactNode } from "react";
import { ChartColumnIcon, GaugeIcon, Maximize2Icon, Minimize2Icon } from "lucide-react";
import { useAppDispatch, useAppSelector } from "@/store";
import { useCompactLayout } from "@/hooks/useCompactLayout";
import { selectAnalyticsExpanded, toggleAnalyticsExpanded } from "@/store/uiSlice";
import { Panel, PanelHeader } from "@/shared/components/Panel";
import { PerformanceView } from "./performance/PerformanceView";
import { UsageView } from "./UsageView";
import styles from "./AnalyticsPanel.module.css";

type Tab = "usage" | "performance";

const TABS: Array<{ id: Tab; label: string; icon: ReactNode }> = [
  { id: "usage", label: "Sessions & Usage", icon: <ChartColumnIcon /> },
  { id: "performance", label: "Performance & Observability", icon: <GaugeIcon /> },
];

export function AnalyticsPanel() {
  const dispatch = useAppDispatch();
  const compact = useCompactLayout();
  const expanded = useAppSelector(selectAnalyticsExpanded);
  const [tab, setTab] = useState<Tab>("usage");
  return (
    <Panel>
      <PanelHeader
        icon={<ChartColumnIcon />}
        actions={
          !compact ? (
            <button
              type="button"
              className={styles.expandBtn}
              onClick={() => dispatch(toggleAnalyticsExpanded())}
              aria-pressed={expanded}
            >
              {expanded ? <Minimize2Icon /> : <Maximize2Icon />}
              {expanded ? "Split view" : "Full width"}
            </button>
          ) : undefined
        }
      >
        Analytics
      </PanelHeader>
      <div className={styles.tabBar} role="tablist">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id}
            className={tab === t.id ? styles.tabActive : styles.tab} onClick={() => setTab(t.id)}>
            {t.icon} {t.label}
          </button>
        ))}
      </div>
      {tab === "usage" ? <UsageView /> : <PerformanceView />}
    </Panel>
  );
}
