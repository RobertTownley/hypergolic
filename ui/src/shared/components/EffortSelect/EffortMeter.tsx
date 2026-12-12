import type { Effort } from "@/shared/types/session";
import { cx } from "@/utils/cx";
import styles from "./EffortSelect.module.css";

export const EFFORT_LABELS: Record<Effort, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "X-High",
  max: "Max",
};

export function formatEffortLabel(effort: Effort): string {
  return EFFORT_LABELS[effort] ?? effort;
}

export function EffortMeter({
  level,
  options,
  custom,
}: {
  level: Effort | null;
  options: readonly Effort[];
  custom: boolean;
}) {
  const activeIdx = level ? options.indexOf(level) : -1;
  const total = Math.max(options.length, 3);
  return (
    <span className={styles.meter} aria-hidden="true">
      {Array.from({ length: total }, (_, i) => {
        const height = Math.round(4 + ((i + 1) / total) * 7);
        const lit = activeIdx >= 0 && i <= activeIdx;
        return (
          <span
            key={i}
            className={cx(styles.bar, lit && (custom ? styles.barCustom : styles.barLit))}
            style={{ height: `${height}px` }}
          />
        );
      })}
    </span>
  );
}
