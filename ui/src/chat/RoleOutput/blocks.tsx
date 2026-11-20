import { useState } from "react";
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react";
import { MarkdownContent } from "@/chat/MarkdownContent";
import { Chip } from "@/shared/components";
import type { FieldUiSpec, OutputTone } from "@/types/api";
import { cx } from "@/utils/cx";
import styles from "./RoleOutput.module.css";

export function toChipTone(tone?: OutputTone): "neutral" | "ok" | "error" | "warning" | "info" {
  switch (tone) {
    case "success":
      return "ok";
    case "danger":
      return "error";
    case "warning":
      return "warning";
    case "info":
      return "info";
    default:
      return "neutral";
  }
}

export function FieldBlock({
  spec,
  value,
  onQuickReply,
}: {
  spec: FieldUiSpec;
  value: unknown;
  onQuickReply?: (text: string) => void;
}) {
  if (value === undefined || value === null || value === "") return null;

  switch (spec.component) {
    case "markdown":
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <MarkdownContent text={String(value)} />
        </div>
      );

    case "text":
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <p className={spec.mono ? styles.textMono : styles.text}>{String(value)}</p>
        </div>
      );

    case "callout": {
      const tone = spec.tone ?? "info";
      return (
        <div className={cx(styles.callout, styles[`tone_${tone}`])}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <MarkdownContent text={String(value)} />
        </div>
      );
    }

    case "badge": {
      const text = String(value);
      const tone = spec.tones?.[text] ?? spec.tone ?? "neutral";
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <div>
            <Chip tone={toChipTone(tone)}>{text}</Chip>
          </div>
        </div>
      );
    }

    case "code": {
      const fenced = `\`\`\`${spec.language ?? ""}\n${String(value)}\n\`\`\``;
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <MarkdownContent text={fenced} />
        </div>
      );
    }

    case "file_ref":
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <code className={styles.fileRef}>{String(value)}</code>
        </div>
      );

    case "file_list": {
      if (!Array.isArray(value)) return null;
      const items = value.map(String).filter(Boolean);
      if (items.length === 0 && spec.hide_empty !== false) return null;
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <div className={styles.fileList}>
            {items.map((path, i) => (
              <code key={`${path}-${i}`} className={styles.fileRef}>
                {path}
              </code>
            ))}
          </div>
        </div>
      );
    }

    case "chips": {
      if (!Array.isArray(value)) return null;
      const items = value.map(String).filter(Boolean);
      if (items.length === 0 && spec.hide_empty !== false) return null;
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <div className={styles.chips}>
            {items.map((opt, i) => (
              <button
                key={`${opt}-${i}`}
                type="button"
                className={styles.chipButton}
                disabled={!onQuickReply}
                onClick={() => onQuickReply?.(opt)}
              >
                {opt}
              </button>
            ))}
          </div>
        </div>
      );
    }

    case "kv": {
      if (!Array.isArray(value)) return null;
      const entries = value.filter(
        (v): v is { key: string; value: string } =>
          Boolean(v) && typeof v === "object" && "key" in v && "value" in v,
      );
      if (entries.length === 0 && spec.hide_empty !== false) return null;
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <dl className={styles.kvList}>
            {entries.map((entry, i) => (
              <div key={`${entry.key}-${i}`} style={{ display: "contents" }}>
                <dt className={styles.kvKey}>{entry.key}</dt>
                <dd className={styles.kvVal}>{entry.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      );
    }

    case "record": {
      if (!value || typeof value !== "object" || Array.isArray(value)) return null;
      const rec = value as Record<string, unknown>;
      const fields = spec.fields ?? [];
      return (
        <div className={cx(styles.record, spec.tone === "danger" && styles.recordDanger)}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          {fields.map((child, i) => (
            <FieldBlock
              key={child.name ?? i}
              spec={child}
              value={child.name ? rec[child.name] : undefined}
              onQuickReply={onQuickReply}
            />
          ))}
        </div>
      );
    }

    case "list":
      return <ListFieldBlock spec={spec} value={value} onQuickReply={onQuickReply} />;

    case "table": {
      if (!Array.isArray(value)) return null;
      const rows = value.filter(
        (v): v is Record<string, unknown> => Boolean(v) && typeof v === "object" && !Array.isArray(v),
      );
      if (rows.length === 0 && spec.hide_empty !== false) return null;
      const cols = spec.fields ?? [];
      return (
        <div className={styles.field}>
          {spec.label && <span className={styles.label}>{spec.label}</span>}
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  {cols.map((col, i) => (
                    <th key={col.name ?? i}>{col.label ?? col.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, ri) => (
                  <tr key={ri}>
                    {cols.map((col, ci) => (
                      <td key={col.name ?? ci}>
                        <FieldBlock
                          spec={{ ...col, label: undefined }}
                          value={col.name ? row[col.name] : undefined}
                          onQuickReply={onQuickReply}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      );
    }

    default:
      return null;
  }
}

function ListFieldBlock({
  spec,
  value,
  onQuickReply,
}: {
  spec: FieldUiSpec;
  value: unknown;
  onQuickReply?: (text: string) => void;
}) {
  const [open, setOpen] = useState(!spec.collapsible);
  if (!Array.isArray(value)) return null;
  if (value.length === 0 && spec.hide_empty !== false) return null;

  const itemSpec = spec.item
    ? { ...spec.item, tone: spec.item.tone ?? spec.tone }
    : { component: "text" as const };
  const title = spec.label ?? spec.name ?? "Items";

  return (
    <div className={styles.field}>
      {spec.collapsible ? (
        <button
          type="button"
          className={styles.collapseToggle}
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
        >
          {open ? <ChevronDownIcon size={12} /> : <ChevronRightIcon size={12} />}
          {title} ({value.length})
        </button>
      ) : (
        spec.label && (
          <span className={styles.label}>
            {title} ({value.length})
          </span>
        )
      )}
      {open && (
        <div className={styles.list}>
          {value.map((item, i) => (
            <FieldBlock key={i} spec={itemSpec} value={item} onQuickReply={onQuickReply} />
          ))}
        </div>
      )}
    </div>
  );
}
