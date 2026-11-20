import { useAppDispatch, useAppSelector } from "@/store";
import { selectLedgerMode, setLedgerMode, type LedgerMode } from "@/store/uiSlice";
import { cx } from "@/utils/cx";
import styles from "./Ledger.module.css";

const MODES: { mode: LedgerMode; label: string }[] = [
  { mode: "summary", label: "Summary" },
  { mode: "trace", label: "Trace" },
];

export function LedgerModeToggle() {
  const dispatch = useAppDispatch();
  const current = useAppSelector(selectLedgerMode);
  return (
    <div className={styles.modeBar}>
      <div className={styles.seg} role="radiogroup" aria-label="Ledger view">
        {MODES.map(({ mode, label }) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={current === mode}
            className={cx(styles.segOption, current === mode && styles.segOn)}
            onClick={() => dispatch(setLedgerMode(mode))}
          >
            {label}
          </button>
        ))}
      </div>
      <kbd className={styles.kbd}>⌘⇧T</kbd>
    </div>
  );
}
