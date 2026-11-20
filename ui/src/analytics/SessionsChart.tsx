import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import type { TimeseriesPoint } from "@/api/analytics";
import { Card } from "@/shared/components/Card";
import styles from "./AnalyticsPanel.module.css";

function SessionsTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number; name: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "var(--color-bg-elevated)", border: "1px solid var(--color-border)", borderRadius: 6, padding: "8px 12px", fontSize: 12 }}>
      <div style={{ color: "var(--color-text-secondary)", marginBottom: 4 }}>{label}</div>
      {payload.map((p) => (
        <div key={p.name} style={{ color: "var(--color-text)" }}>
          <span>{p.name}: </span>
          <span style={{ fontWeight: 600 }}>{p.value}</span>
        </div>
      ))}
    </div>
  );
}

export function SessionsChart({ data }: { data: TimeseriesPoint[] }) {
  return (
    <Card>
      <div className={styles.chartTitle}>Sessions &amp; Messages</div>
      <div className={styles.chartContainer}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border-secondary)" />
            <XAxis dataKey="period" tick={{ fill: "var(--color-text-tertiary)", fontSize: 11 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: "var(--color-text-tertiary)", fontSize: 11 }} axisLine={false} tickLine={false} />
            <Tooltip content={<SessionsTooltip />} />
            <Bar dataKey="sessions" name="Sessions" fill="var(--color-primary)" isAnimationActive={false} />
            <Bar dataKey="messages" name="Messages" fill="var(--color-primary-dim)" opacity={0.5} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}
