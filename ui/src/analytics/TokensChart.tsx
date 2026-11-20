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
import { formatTokens } from "@/shared/formatTokens";
import styles from "./AnalyticsPanel.module.css";

function TokensTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number; name: string; color: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "var(--color-bg-elevated)", border: "1px solid var(--color-border)", borderRadius: 6, padding: "8px 12px", fontSize: 12 }}>
      <div style={{ color: "var(--color-text-secondary)", marginBottom: 4 }}>{label}</div>
      {payload.map((p) => (
        <div key={p.name} style={{ color: p.color, display: "flex", justifyContent: "space-between", gap: 12 }}>
          <span>{p.name}</span>
          <span style={{ fontWeight: 600 }}>{formatTokens(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

export function TokensChart({ data }: { data: TimeseriesPoint[] }) {
  return (
    <Card>
      <div className={styles.chartTitle}>Token Usage</div>
      <div className={styles.chartContainer}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border-secondary)" />
            <XAxis dataKey="period" tick={{ fill: "var(--color-text-tertiary)", fontSize: 11 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: "var(--color-text-tertiary)", fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={formatTokens} />
            <Tooltip content={<TokensTooltip />} />
            <Bar dataKey="input_tokens" name="Input" stackId="a" fill="var(--color-primary)" isAnimationActive={false} />
            <Bar dataKey="output_tokens" name="Output" stackId="a" fill="var(--color-accent)" isAnimationActive={false} />
            <Bar dataKey="cache_write_tokens" name="Cache write" stackId="a" fill="var(--color-primary-light)" isAnimationActive={false} />
            <Bar dataKey="cache_read_tokens" name="Cache read" stackId="a" fill="var(--color-primary-dim)" isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}
