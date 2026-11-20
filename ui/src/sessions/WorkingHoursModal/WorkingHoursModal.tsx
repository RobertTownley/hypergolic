import { ClockIcon } from "lucide-react";
import { Modal } from "@/shared/components/Modal";
import { Button } from "@/shared/components/Button";
import styles from "./WorkingHoursModal.module.css";

interface WorkingHoursModalProps {
  message: string;
  onCancel: () => void;
  onOverride: () => void;
}

export function WorkingHoursModal({ message, onCancel, onOverride }: WorkingHoursModalProps) {
  return (
    <Modal
      onClose={onCancel}
      title="Outside Agent Working Hours"
      icon={<ClockIcon />}
      width={480}
      footer={
        <div className={styles.footerRow}>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button variant="secondary" onClick={onOverride}>Override</Button>
        </div>
      }
    >
      <p className={styles.message}>{message}</p>
    </Modal>
  );
}
