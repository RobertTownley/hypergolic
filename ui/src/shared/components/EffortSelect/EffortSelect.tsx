import { useEffect, useRef, useState } from "react";
import { CheckIcon, ChevronDownIcon } from "lucide-react";
import type { Effort } from "@/shared/types/session";
import { cx } from "@/utils/cx";
import { EffortMeter, formatEffortLabel } from "./EffortMeter";
import styles from "./EffortSelect.module.css";

interface EffortSelectProps {
  value: Effort | null | undefined;
  supportedEfforts: readonly Effort[];
  defaultEffort?: Effort | null;
  onChange: (effort: Effort | null) => void;
  variant?: "chip" | "inline";
  disabled?: boolean;
}

function EffortDropdown({
  items,
  selected,
  focusIdx,
  supportedEfforts,
  defaultEffort,
  fallbackLevel,
  onFocus,
  onChoose,
}: {
  items: readonly (Effort | null)[];
  selected: Effort | null;
  focusIdx: number;
  supportedEfforts: readonly Effort[];
  defaultEffort: Effort | null;
  fallbackLevel: Effort | null;
  onFocus: (idx: number) => void;
  onChoose: (effort: Effort | null) => void;
}) {
  return (
    <div className={styles.dropdown} role="listbox" aria-label="Reasoning effort options">
      {items.map((item, idx) => {
        const active = selected === item;
        return (
          <div key={item ?? "default"}>
            {idx === 1 && <div className={styles.divider} />}
            <button
              type="button"
              role="option"
              aria-selected={active}
              className={cx(
                styles.item,
                focusIdx === idx && styles.itemFocused,
                active && styles.itemSelected,
              )}
              onMouseEnter={() => onFocus(idx)}
              onClick={() => onChoose(item)}
            >
              <span className={styles.itemLeft}>
                <EffortMeter
                  level={item ?? fallbackLevel}
                  options={supportedEfforts}
                  custom={item !== null && active}
                />
                <span>
                  {item ? formatEffortLabel(item) : "Default"}
                  {item === null && defaultEffort && (
                    <span className={styles.defaultHint}> ({formatEffortLabel(defaultEffort)})</span>
                  )}
                </span>
              </span>
              {active && <CheckIcon className={styles.check} />}
            </button>
          </div>
        );
      })}
    </div>
  );
}

export function EffortSelect({
  value,
  supportedEfforts,
  defaultEffort = null,
  onChange,
  variant = "chip",
  disabled = false,
}: EffortSelectProps) {
  const [open, setOpen] = useState(false);
  const [focusIdx, setFocusIdx] = useState(0);
  const wrapperRef = useRef<HTMLDivElement>(null);

  const selected = value ?? null;
  const fallbackLevel: Effort | null =
    defaultEffort ?? (supportedEfforts.includes("high") ? "high" : null);
  const effective = selected ?? defaultEffort ?? null;
  const isCustom = selected !== null;
  const items: (Effort | null)[] = [null, ...supportedEfforts];

  useEffect(() => {
    if (!open) return;
    function handleOutside(e: MouseEvent) {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open]);

  if (supportedEfforts.length === 0) return null;

  const triggerText = effective ? formatEffortLabel(effective) : "Default";
  const tooltipText = isCustom
    ? `Reasoning effort: ${triggerText}`
    : defaultEffort
      ? `Reasoning effort: ${formatEffortLabel(defaultEffort)} (model default)`
      : "Reasoning effort: Default";

  function openMenu() {
    if (disabled) return;
    setFocusIdx(Math.max(0, items.indexOf(selected)));
    setOpen(true);
  }

  function choose(next: Effort | null) {
    setOpen(false);
    if (next !== selected) onChange(next);
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        e.stopPropagation();
        openMenu();
      }
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      e.stopPropagation();
      setFocusIdx((i) => (i + 1) % items.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      e.stopPropagation();
      setFocusIdx((i) => (i - 1 + items.length) % items.length);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      choose(items[focusIdx] ?? null);
    }
  }

  const triggerClass =
    variant === "inline"
      ? cx(styles.inlineTrigger, isCustom && styles.inlineCustom)
      : cx(styles.chipTrigger, isCustom && styles.chipCustom);

  return (
    <div className={styles.wrapper} ref={wrapperRef} onKeyDown={handleKeyDown}>
      <button
        type="button"
        className={triggerClass}
        onClick={() => (open ? setOpen(false) : openMenu())}
        disabled={disabled}
        aria-label="Reasoning effort"
        aria-haspopup="listbox"
        aria-expanded={open}
        title={tooltipText}
      >
        <EffortMeter level={selected ?? fallbackLevel} options={supportedEfforts} custom={isCustom} />
        <span>{triggerText}</span>
        <ChevronDownIcon className={styles.caret} />
      </button>
      {open && (
        <EffortDropdown
          items={items}
          selected={selected}
          focusIdx={focusIdx}
          supportedEfforts={supportedEfforts}
          defaultEffort={defaultEffort}
          fallbackLevel={fallbackLevel}
          onFocus={setFocusIdx}
          onChoose={choose}
        />
      )}
    </div>
  );
}
