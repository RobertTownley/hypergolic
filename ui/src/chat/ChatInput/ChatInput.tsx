import { ArrowUpIcon, GitBranchIcon, PaperclipIcon, XIcon } from "lucide-react";
import type { ContentBlock } from "@/types/api";
import { useAppSelector } from "@/store";
import { modelLabel, selectDefaultRole, selectModels } from "@/store/uiSlice";
import { EffortSelect } from "@/shared/components";
import { ImageModal } from "@/modals/ImageModal";
import { CodeSelectionModal } from "@/modals/CodeSelectionModal";
import { SlashMenu } from "./SlashMenu";
import { AttachmentBar } from "./AttachmentBar";
import { useChatInput } from "./useChatInput";
import { cx } from "@/utils/cx";
import styles from "./ChatInput.module.css";

interface ChatInputProps {
  sessionId: string;
  onSend: (message: string, contentBlocks?: ContentBlock[], workflowId?: string) => void;
  streaming: boolean;
}

export function ChatInput({ sessionId, onSend, streaming }: ChatInputProps) {
  const {
    text,
    selectedWorkflow,
    menu,
    allAttachments,
    uploading,
    dragOver,
    previewAttachment,
    textareaRef,
    fileInputRef,
    setPreviewAttachment,
    removeAttachment,
    handleSend,
    handleKeyDown,
    handleDragOver,
    handleDragLeave,
    handleDrop,
    handleFileSelect,
    handlePaste,
    handleTextChange,
    clearWorkflow,
    openFilePicker,
    supportedEfforts,
    defaultEffort,
    handleEffortChange,
  } = useChatInput({ sessionId, onSend });
  const session = useAppSelector((s) => s.sessions.entities[sessionId]);
  const models = useAppSelector(selectModels);
  const defaultRole = useAppSelector(selectDefaultRole) ?? "generalist";
  const imageAttachments = allAttachments.flatMap((a) => (a.type === "image" ? [a] : []));
  const activeModel = session?.model ? modelLabel(models, session.model) : null;
  const customRole = session && session.role !== defaultRole ? session.role : null;

  return (
    <div
      className={cx(styles.container, dragOver && styles.dragOver)}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <AttachmentBar
        attachments={allAttachments}
        uploading={uploading}
        onPreview={setPreviewAttachment}
        onRemove={removeAttachment}
      />
      <div className={cx(styles.inputWrapper, streaming && styles.inputStreaming)}>
        {menu.open && (
          <SlashMenu
            commands={menu.items}
            selectedIndex={menu.selectedIndex}
            onSelect={menu.select}
            onHover={menu.setIndex}
          />
        )}
        <div className={styles.inputRow}>
          {selectedWorkflow && (
            <span className={styles.workflowPill}>
              <GitBranchIcon />
              {selectedWorkflow.name}
              <button className={styles.workflowClear} onClick={clearWorkflow} aria-label="Clear workflow">
                <XIcon />
              </button>
            </span>
          )}
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept="image/*,application/pdf"
            onChange={handleFileSelect}
            style={{ display: "none" }}
          />
          <textarea
            ref={textareaRef}
            className={styles.textarea}
            rows={1}
            value={text}
            onChange={handleTextChange}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder={dragOver ? "Drop images or PDFs here..." : streaming ? "Send a message to interrupt..." : "Send a message..."}
          />
        </div>
        <div className={styles.composerBar}>
          <div className={styles.composerMeta}>
            {activeModel && <span className={styles.metaChip}>{activeModel}</span>}
            {session && supportedEfforts.length > 0 && (
              <EffortSelect
                value={session.effort ?? null}
                supportedEfforts={supportedEfforts}
                defaultEffort={defaultEffort}
                onChange={handleEffortChange}
                variant="chip"
              />
            )}
            {customRole && <span className={styles.roleChip}>{customRole}</span>}
          </div>
          <div className={styles.actions}>
            <button
              type="button"
              aria-label="Attach files"
              onClick={openFilePicker}
              disabled={streaming}
              className={styles.attachButton}
            >
              <PaperclipIcon />
            </button>
            <button
              type="button"
              aria-label={streaming ? "Send interrupt" : "Send"}
              onClick={handleSend}
              disabled={!text.trim() && allAttachments.length === 0}
              className={cx(styles.sendButton, streaming && styles.interruptButton)}
            >
              <ArrowUpIcon />
            </button>
          </div>
        </div>
      </div>

      {previewAttachment?.type === "image" && (
        <ImageModal
          images={imageAttachments.map((a) => ({ src: a.preview, alt: a.filename }))}
          startIndex={Math.max(0, imageAttachments.indexOf(previewAttachment))}
          onClose={() => setPreviewAttachment(null)}
        />
      )}
      {previewAttachment?.type === "code_selection" && (
        <CodeSelectionModal
          selection={previewAttachment.selection}
          onClose={() => setPreviewAttachment(null)}
        />
      )}
    </div>
  );
}
