import { PaperclipIcon } from "lucide-react";
import { Tooltip } from "@/shared/components/Tooltip";
import { cx } from "@/utils/cx";
import styles from "./Catalog.module.css";

interface AttachButtonProps {
  label: string;
  onClick: () => void;
  canAttach: boolean;
  compact?: boolean;
}

export function AttachButton({ label, onClick, canAttach, compact }: AttachButtonProps) {
  return (
    <Tooltip title={canAttach ? label : "Open a session to attach references"}>
      <button
        className={cx(styles.attachBtn, compact && styles.attachBtnCompact)}
        onClick={onClick}
        disabled={!canAttach}
        aria-label={label}
      >
        <PaperclipIcon />
        {!compact && "Attach"}
      </button>
    </Tooltip>
  );
}
