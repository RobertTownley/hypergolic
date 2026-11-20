import { AttachButton } from "./AttachButton";
import type { Section } from "./sections";
import styles from "./Catalog.module.css";

interface SectionOutlineProps {
  sections: Section[];
  canAttach: boolean;
  onAttach: (start: number, end: number) => void;
}

/** Headings of a markdown body, each attachable as its line range. */
export function SectionOutline({ sections, canAttach, onAttach }: SectionOutlineProps) {
  if (sections.length < 2) return null;
  return (
    <nav className={styles.outline} aria-label="Sections">
      {sections.map((s) => (
        <div key={s.startLine} className={styles.outlineItem} style={{ paddingLeft: 8 + (s.level - 1) * 12 }}>
          <span className={styles.outlineTitle} title={`Lines ${s.startLine}-${s.endLine}`}>{s.title}</span>
          <span className={styles.outlineLines}>L{s.startLine}–{s.endLine}</span>
          <AttachButton
            compact
            label={`Attach section "${s.title}"`}
            onClick={() => onAttach(s.startLine, s.endLine)}
            canAttach={canAttach}
          />
        </div>
      ))}
    </nav>
  );
}
