import { useState } from "react";
import { MessageCircleQuestionIcon, SendIcon } from "lucide-react";
import { Button } from "@/shared/components/Button";
import { ApprovalContainer, sharedStyles } from "@/approvals/ApprovalShared";
import type { PendingApproval } from "@/store/messagesSlice";
import styles from "./QuestionInput.module.css";

interface QuestionInputProps {
  approval: PendingApproval;
  onAnswer: (answer: string) => void;
}

export function QuestionInput({ approval, onAnswer }: QuestionInputProps) {
  const [other, setOther] = useState("");
  const question = approval.question ?? { text: "", options: [] };

  const submitOther = () => {
    const text = other.trim();
    if (text) onAnswer(text);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    const tag = (e.target as HTMLElement).tagName;
    if (tag === "TEXTAREA") return;
    const n = Number(e.key);
    if (n >= 1 && n <= question.options.length) {
      e.preventDefault();
      onAnswer(question.options[n - 1]);
    }
  };

  return (
    <ApprovalContainer onKeyDown={handleKeyDown} ariaLabel="Question">
      <div className={sharedStyles.header}>
        <MessageCircleQuestionIcon className={styles.icon} />
        <span className={sharedStyles.label}>Question</span>
      </div>
      <div className={sharedStyles.body}>
        <p className={styles.text}>{question.text}</p>
      </div>
      {question.options.length > 0 && (
        <div className={styles.options}>
          {question.options.map((option, i) => (
            <Button key={i} variant="secondary" className={styles.option} onClick={() => onAnswer(option)}>
              <span className={sharedStyles.shortcutHint}>{i + 1}</span> {option}
            </Button>
          ))}
        </div>
      )}
      <div className={sharedStyles.denyInputRow}>
        <textarea
          className={`${sharedStyles.denyInput} ${styles.other}`}
          value={other}
          onChange={(e) => setOther(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submitOther();
            }
          }}
          placeholder={question.options.length ? "Other (Enter to send)" : "Your answer (Enter to send)"}
          rows={1}
        />
        <Button size="small" variant="primary" icon={<SendIcon />} disabled={!other.trim()} onClick={submitOther}>
          Send
        </Button>
      </div>
    </ApprovalContainer>
  );
}
