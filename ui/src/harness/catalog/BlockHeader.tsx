import { FileCodeIcon } from "lucide-react";
import { useAppDispatch } from "@/store";
import { selectBlock } from "@/store/catalogSlice";
import { Text } from "@/shared/components/Text";
import { Tooltip } from "@/shared/components/Tooltip";
import type { BuildingBlock } from "@/types/api";
import { AttachButton } from "./AttachButton";
import { referencePath } from "./blocks";
import { KIND_ICONS } from "./icons";
import { useOpenSource } from "./useOpenSource";
import styles from "./Catalog.module.css";

function Relations({ block }: { block: BuildingBlock }) {
  const dispatch = useAppDispatch();
  if (block.relations.length === 0) return null;
  return (
    <div className={styles.relations}>
      {block.relations.map((r) => (
        <button
          key={`${r.label}:${r.ref.kind}:${r.ref.id}`}
          className={styles.relation}
          onClick={() => dispatch(selectBlock(r.ref))}
          title={`${r.label}: ${r.ref.kind} ${r.ref.id}`}
        >
          <span className={styles.relationLabel}>{r.label}</span>
          <span className={styles.relationIcon}>{KIND_ICONS[r.ref.kind]}</span>
          {r.ref.id}
        </button>
      ))}
    </div>
  );
}

function Details({ block }: { block: BuildingBlock }) {
  return (
    <dl className={styles.details}>
      <dt>origin</dt>
      <dd>{block.origin}</dd>
      {Object.entries(block.details).map(([k, v]) => (
        <div key={k} className={styles.detailPair}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

interface BlockHeaderProps {
  block: BuildingBlock;
  canAttach: boolean;
  onAttachAll: () => void;
}

export function BlockHeader({ block, canAttach, onAttachAll }: BlockHeaderProps) {
  const openSource = useOpenSource();
  const harnessPath = block.harness_path;
  return (
    <div className={styles.blockHeader}>
      <div className={styles.blockTitleRow}>
        <span className={styles.blockKindIcon}>{KIND_ICONS[block.kind]}</span>
        <span className={styles.blockName}>{block.name}</span>
        <span className={styles.blockKind}>{block.kind}</span>
        {block.builtin && <span className={styles.builtinMark}>built-in</span>}
        <span className={styles.spacer} />
        {harnessPath && (
          <Tooltip title="Open in Harness Source Code">
            <button className={styles.attachBtn} onClick={() => openSource(harnessPath)}>
              <FileCodeIcon /> Source
            </button>
          </Tooltip>
        )}
        <AttachButton label={`Attach all of ${block.id}`} onClick={onAttachAll} canAttach={canAttach} />
      </div>
      <Text className={styles.blockPath} ellipsis title={referencePath(block)}>
        <code>{block.id}</code> · {referencePath(block)}
      </Text>
      {block.description && <p className={styles.blockDesc}>{block.description}</p>}
      <Details block={block} />
      {block.tags.length > 0 && (
        <div className={styles.tags}>
          {block.tags.map((t) => <span key={t} className={styles.tag}>{t}</span>)}
        </div>
      )}
      <Relations block={block} />
    </div>
  );
}
