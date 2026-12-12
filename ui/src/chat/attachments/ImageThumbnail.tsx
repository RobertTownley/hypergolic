import { useBlockDataUrl, useGalleryImage } from "@/shared/components/ImageGallery";
import type { ContentBlock } from "@/types/api";
import styles from "./attachments.module.css";

export function ImageThumbnail({ block }: { block: ContentBlock }) {
  const src = useBlockDataUrl(block);
  const { ref, open, modal } = useGalleryImage<HTMLDivElement>(src, "Attached image");

  if (!src) return null;

  return (
    <>
      <div ref={ref} className={styles.imageThumbnail} onClick={open}>
        <img src={src} alt="Attached image" className={styles.thumbnailImg} />
      </div>
      {modal}
    </>
  );
}
