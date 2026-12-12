import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeftIcon, ChevronRightIcon, XIcon } from "lucide-react";
import styles from "./ImageModal.module.css";

export interface GalleryImage {
  src: string;
  alt: string;
}

interface ImageModalProps {
  images: GalleryImage[];
  startIndex?: number;
  onClose: () => void;
}

export function ImageModal({ images, startIndex = 0, onClose }: ImageModalProps) {
  const [index, setIndex] = useState(startIndex);
  const count = images.length;
  const multiple = count > 1;
  const current = images[Math.min(index, count - 1)];

  useEffect(() => {
    const step = (delta: number) => setIndex((i) => (i + delta + count) % count);
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (multiple && e.key === "ArrowLeft") step(-1);
      else if (multiple && e.key === "ArrowRight") step(1);
      else return;
      e.preventDefault();
      e.stopPropagation();
    };
    document.addEventListener("keydown", handleKeyDown, true);
    return () => document.removeEventListener("keydown", handleKeyDown, true);
  }, [count, multiple, onClose]);

  if (!current) return null;

  const go = (delta: number) => (e: React.MouseEvent) => {
    e.stopPropagation();
    setIndex((i) => (i + delta + count) % count);
  };

  // Portaled: ancestors with paint containment (content-visibility on ledger
  // turns) would otherwise trap this fixed overlay inside their box.
  return createPortal(
    <div className={styles.overlay} onClick={onClose} role="dialog" aria-modal="true" aria-label={current.alt}>
      <div className={styles.content} onClick={(e) => e.stopPropagation()}>
        <img src={current.src} alt={current.alt} className={styles.image} />
        <button className={styles.closeButton} onClick={onClose} aria-label="Close">
          <XIcon />
        </button>
      </div>
      {multiple && (
        <>
          <button className={`${styles.navButton} ${styles.prev}`} onClick={go(-1)} aria-label="Previous attachment">
            <ChevronLeftIcon />
          </button>
          <button className={`${styles.navButton} ${styles.next}`} onClick={go(1)} aria-label="Next attachment">
            <ChevronRightIcon />
          </button>
          <div className={styles.counter} onClick={(e) => e.stopPropagation()} aria-live="polite">
            {index + 1} / {count} attachments
          </div>
        </>
      )}
    </div>,
    document.body,
  );
}
