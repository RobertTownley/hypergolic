import { ChevronLeftIcon, ChevronRightIcon, ZapIcon } from "lucide-react";
import type { Effort } from "@/types/api";
import { Modal } from "@/shared/components/Modal";
import { BranchSelect, EffortSelect } from "@/shared/components";
import {
  useNewSessionModal,
  type ColumnPager,
  type OptionItem,
} from "./useNewSessionModal";
import styles from "./NewSessionModal.module.css";

interface NewSessionModalProps {
  onClose: () => void;
  onCreate: (
    projectId: string,
    baseBranch: string,
    model: string,
    role: string,
    effort?: Effort | null,
  ) => void;
}

function ColumnHeader({ label, pager }: { label: string; pager: ColumnPager }) {
  return (
    <div className={styles.columnHeader}>
      <label className={styles.label}>{label}</label>
      {pager.totalPages > 1 && (
        <div className={styles.pager}>
          <button
            type="button"
            className={styles.pageBtn}
            onClick={pager.prevPage}
            disabled={pager.page === 0}
            aria-label={`Previous ${label.toLowerCase()} page`}
          >
            <ChevronLeftIcon />
          </button>
          <span className={styles.pageIndicator}>
            {pager.page + 1} / {pager.totalPages}
          </span>
          <button
            type="button"
            className={styles.pageBtn}
            onClick={pager.nextPage}
            disabled={pager.page >= pager.totalPages - 1}
            aria-label={`Next ${label.toLowerCase()} page`}
          >
            <ChevronRightIcon />
          </button>
        </div>
      )}
    </div>
  );
}

export function NewSessionModal({ onClose, onCreate }: NewSessionModalProps) {
  const {
    selectedProjectId,
    setSelectedProjectId,
    model,
    setModel,
    modelOptions,
    modelPager,
    effort,
    setEffort,
    supportedEfforts,
    defaultEffort,
    role,
    setRole,
    roleOptions,
    rolePager,
    baseBranch,
    setBaseBranch,
    branches,
    branchesLoading,
    projectOptions,
    projectPager,
    canSubmit,
    handleKeyDown,
  } = useNewSessionModal(onCreate);

  return (
    <Modal
      onClose={onClose}
      onKeyDown={handleKeyDown}
      title="New Session"
      icon={<ZapIcon />}
      width={720}
      footer={
        <div className={styles.footerRow}>
          <div className={styles.footerControls}>
            <span className={styles.hint}>
              Base branch:{" "}
              <BranchSelect
                branches={branches}
                value={baseBranch || null}
                onSelect={setBaseBranch}
                loading={branchesLoading}
                placeholder="Select branch"
              />
            </span>
            {supportedEfforts.length > 0 && (
              <span className={styles.hint}>
                Effort:{" "}
                <EffortSelect
                  value={effort}
                  supportedEfforts={supportedEfforts}
                  defaultEffort={defaultEffort}
                  onChange={setEffort}
                  variant="inline"
                />
              </span>
            )}
          </div>
          <span className={styles.hint}>
            Press <kbd className={styles.kbd}>Enter</kbd> to create
          </span>
          <button
            className={styles.createBtn}
            disabled={!canSubmit}
            onClick={() => onCreate(selectedProjectId, baseBranch, model, role, effort)}
          >
            Create Session
          </button>
        </div>
      }
    >
      <div className={styles.columns}>
        <div className={styles.column}>
          <ColumnHeader label="Project" pager={projectPager} />
          <div className={`${styles.optionList} ${projectPager.totalPages > 1 ? styles.paginatedSingleLine : ""}`}>
            {projectOptions.map((opt: OptionItem) => (
              <button
                key={opt.value}
                className={`${styles.optionBtn} ${opt.value === selectedProjectId ? styles.active : ""}`}
                onClick={() => setSelectedProjectId(opt.value)}
              >
                {opt.shortcut && (
                  <kbd className={styles.kbd}>{opt.shortcut.toUpperCase()}</kbd>
                )}
                <span className={styles.optionLabel}>{opt.label}</span>
              </button>
            ))}
          </div>
        </div>

        <div className={styles.column}>
          <ColumnHeader label="Model" pager={modelPager} />
          <div className={`${styles.optionList} ${modelPager.totalPages > 1 ? styles.paginatedTwoLine : ""}`}>
            {modelOptions.map((opt) => (
              <button
                key={opt.value}
                className={`${styles.optionBtn} ${opt.value === model ? styles.active : ""}`}
                onClick={() => setModel(opt.value)}
                title={`${opt.label} · ${opt.provider} · ${opt.price}`}
              >
                {opt.shortcut && <kbd className={styles.kbd}>{opt.shortcut}</kbd>}
                <span className={styles.optionText}>
                  <span className={styles.optionLabel}>{opt.label}</span>
                  <span className={styles.optionMeta}>{opt.provider} · {opt.price}</span>
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className={styles.column}>
          <ColumnHeader label="Role" pager={rolePager} />
          <div className={`${styles.optionList} ${rolePager.totalPages > 1 ? styles.paginatedSingleLine : ""}`}>
            {roleOptions.map((opt: OptionItem) => (
              <button
                key={opt.value}
                className={`${styles.optionBtn} ${opt.value === role ? styles.active : ""}`}
                onClick={() => setRole(opt.value)}
              >
                {opt.shortcut && (
                  <kbd className={styles.kbd}>{opt.shortcut.toUpperCase()}</kbd>
                )}
                <span className={styles.optionLabel}>{opt.label}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </Modal>
  );
}
