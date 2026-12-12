import { BookIcon, FileTextIcon, PanelLeftCloseIcon } from "lucide-react";
import { useAppDispatch } from "@/store";
import { toggleSubSidebar } from "@/store/uiSlice";
import { useDocs } from "@/docs/hooks/useDocs";
import { Panel, PanelHeader, PanelBody } from "@/shared/components/Panel";
import { IconButton, ListItem, Spinner } from "@/shared/components";
import styles from "./DocsPanel.module.css";

export function DocsPanel() {
  const dispatch = useAppDispatch();
  const { entries, entriesLoading, selectedSlug, selectDoc } = useDocs();

  return (
    <Panel>
      <PanelHeader
        icon={<BookIcon />}
        actions={
          <IconButton
            icon={<PanelLeftCloseIcon />}
            tooltip="Hide docs navigation"
            onClick={() => dispatch(toggleSubSidebar("help"))}
          />
        }
      >
        Docs
      </PanelHeader>
      <PanelBody scrollable>
        {entriesLoading && entries.length === 0 ? (
          <Spinner centered />
        ) : (
          entries.map((entry) => (
            <ListItem
              key={entry.slug}
              onClick={() => selectDoc(entry.slug)}
              selected={entry.slug === selectedSlug}
              padding="compact"
              bordered={false}
              className={entry.slug === selectedSlug ? styles.docItemActive : ""}
            >
              <div className={styles.docItemRow}>
                <FileTextIcon className={styles.docIcon} />
                <span className={styles.docTitle}>{entry.title}</span>
              </div>
            </ListItem>
          ))
        )}
      </PanelBody>
    </Panel>
  );
}
