import { RefreshCwIcon, SearchIcon, XIcon } from "lucide-react";
import { IconButton } from "@/shared/components";
import { Text } from "@/shared/components/Text";
import { Spinner } from "@/shared/components/Spinner";
import { Panel, PanelBody } from "@/shared/components/Panel";
import { cx } from "@/utils/cx";
import type { SourceFilter } from "@/store/catalogSlice";
import { KIND_LABELS, KIND_ORDER } from "./blocks";
import { KIND_ICONS } from "./icons";
import { useCatalog } from "./useCatalog";
import styles from "./Catalog.module.css";

const SOURCES: { value: SourceFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "mine", label: "My harness" },
  { value: "builtin", label: "Built-in" },
];

export function CatalogSidebar() {
  const {
    loading, loaded, error, query, kinds, source, groups, counts, selected,
    refresh, select, setQuery, toggleKind, clearKinds, setSource,
  } = useCatalog();
  const total = [...groups.values()].reduce((n, g) => n + g.length, 0);

  return (
    <Panel>
      <div className={styles.filters}>
        <div className={styles.searchRow}>
          <SearchIcon className={styles.searchIcon} />
          <input
            className={styles.search}
            placeholder="Filter by name, tag, or content…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Filter building blocks"
          />
          {query && (
            <button className={styles.clearBtn} onClick={() => setQuery("")} aria-label="Clear filter">
              <XIcon />
            </button>
          )}
          <IconButton
            size="small"
            icon={<RefreshCwIcon />}
            onClick={refresh}
            disabled={loading}
            tooltip="Reload from the running harness"
            aria-label="Reload building blocks"
          />
        </div>
        <div className={styles.kindChips} role="group" aria-label="Kinds">
          <button
            className={cx(styles.kindChip, kinds.length === 0 && styles.kindChipActive)}
            onClick={clearKinds}
          >
            All
          </button>
          {KIND_ORDER.map((kind) => (
            <button
              key={kind}
              className={cx(styles.kindChip, kinds.includes(kind) && styles.kindChipActive)}
              onClick={() => toggleKind(kind)}
              aria-pressed={kinds.includes(kind)}
              data-kind={kind}
            >
              {KIND_LABELS[kind]} <span className={styles.kindCount}>{counts[kind]}</span>
            </button>
          ))}
        </div>
        <div className={styles.sourceToggle} role="radiogroup" aria-label="Source">
          {SOURCES.map((s) => (
            <button
              key={s.value}
              role="radio"
              aria-checked={source === s.value}
              className={cx(styles.sourceBtn, source === s.value && styles.sourceBtnActive)}
              onClick={() => setSource(s.value)}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <PanelBody scrollable className={styles.list}>
        {error ? (
          <Text type="danger" className={styles.message}>{error}</Text>
        ) : !loaded ? (
          <Spinner centered />
        ) : total === 0 ? (
          <Text className={styles.message}>No building blocks match.</Text>
        ) : (
          [...groups.entries()].map(([kind, matches]) => (
            <section key={kind} className={styles.group}>
              <div className={styles.groupHeader}>
                <span className={styles.groupIcon}>{KIND_ICONS[kind]}</span>
                {KIND_LABELS[kind]}
                <span className={styles.kindCount}>{matches.length}</span>
              </div>
              {matches.map(({ block, contentOnly }) => {
                const active = selected?.kind === block.kind && selected.id === block.id;
                return (
                  <button
                    key={`${block.kind}:${block.id}`}
                    className={cx(styles.item, active && styles.itemActive)}
                    onClick={() => select({ kind: block.kind, id: block.id })}
                    aria-current={active || undefined}
                    data-block={`${block.kind}:${block.id}`}
                  >
                    <span className={styles.itemTitle}>
                      <span className={styles.itemId}>{block.id}</span>
                      {block.builtin && <span className={styles.builtinMark} title="Ships with Hypergolic">built-in</span>}
                      {contentOnly && <span className={styles.bodyMark} title="Matched in the body">body</span>}
                    </span>
                    {block.description && <span className={styles.itemDesc}>{block.description}</span>}
                  </button>
                );
              })}
            </section>
          ))
        )}
      </PanelBody>
    </Panel>
  );
}
