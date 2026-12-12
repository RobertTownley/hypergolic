import type { ParsedStructuredCommand } from "./parseStructuredCommand";
import { cx } from "@/utils/cx";
import styles from "./Trace.module.css";

export function StructuredCommand({ parsed }: { parsed: ParsedStructuredCommand }) {
  return (
    <div className={styles.structuredCmd}>
      <div className={styles.structuredHeader}>
        <span className={styles.structuredName}>{parsed.command}</span>
        {parsed.isProd && <span className={styles.prodChip}>PROD</span>}
        {parsed.pills.map((pill) => (
          <span
            key={pill.key}
            className={cx(styles.cmdPill, pill.danger && styles.cmdPillDanger)}
          >
            <span className={styles.cmdPillKey}>{pill.key}</span>
            <span className={styles.cmdPillVal}>{pill.value}</span>
          </span>
        ))}
      </div>
      {parsed.execLine && (
        <pre className={styles.structuredArgs}>{parsed.execLine}</pre>
      )}
    </div>
  );
}
