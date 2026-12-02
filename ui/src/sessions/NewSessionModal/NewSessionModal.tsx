import { ZapIcon } from "lucide-react";
import { Modal } from "@/shared/components/Modal";
import { BranchSelect } from "@/shared/components";
import { useNewSessionModal, PROJECT_SHORTCUTS, ROLE_SHORTCUTS } from "./useNewSessionModal";
import styles from "./NewSessionModal.module.css";

interface OptionItem {
  value: string;
  label: string;
}

interface NewSessionModalProps {
  onClose: () => void;
  onCreate: (projectId: string, baseBranch: string, model: string, role: string) => void;
}

export function NewSessionModal({ onClose, onCreate }: NewSessionModalProps) {
  const {
    selectedProjectId, setSelectedProjectId,
    model, setModel,
    modelOptions,
    role, setRole,
    baseBranch, setBaseBranch,
    branches, branchesLoading,
    projectOptions, roleOptions,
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
          <span className={styles.hint}>
            Press <kbd className={styles.kbd}>Enter</kbd> to create
          </span>
          <button
            className={styles.createBtn}
            disabled={!canSubmit}
            onClick={() => onCreate(selectedProjectId, baseBranch, model, role)}
          >
            Create Session
          </button>
        </div>
      }
    >
      <div className={styles.columns}>
        <div className={styles.column}>
          <label className={styles.label}>Project</label>
          <div className={styles.optionList}>
            {projectOptions.map((opt: OptionItem, i: number) => (
              <button
                key={opt.value}
                className={`${styles.optionBtn} ${opt.value === selectedProjectId ? styles.active : ""}`}
                onClick={() => setSelectedProjectId(opt.value)}
              >
                {i < PROJECT_SHORTCUTS.length && (
                  <kbd className={styles.kbd}>{PROJECT_SHORTCUTS[i].toUpperCase()}</kbd>
                )}
                <span className={styles.optionLabel}>{opt.label}</span>
              </button>
            ))}
          </div>
        </div>

        <div className={styles.column}>
          <label className={styles.label}>Model</label>
          <div className={`${styles.optionList} ${styles.scrollList}`}>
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
          <label className={styles.label}>Role</label>
          <div className={styles.optionList}>
            {roleOptions.map((opt: OptionItem, i: number) => (
              <button
                key={opt.value}
                className={`${styles.optionBtn} ${opt.value === role ? styles.active : ""}`}
                onClick={() => setRole(opt.value)}
              >
                {i < ROLE_SHORTCUTS.length && (
                  <kbd className={styles.kbd}>{ROLE_SHORTCUTS[i].toUpperCase()}</kbd>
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
