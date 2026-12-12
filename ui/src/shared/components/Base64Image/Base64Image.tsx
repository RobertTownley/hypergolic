import { useBlockDataUrl, useGalleryImage } from "@/shared/components/ImageGallery";
import type { ContentBlock } from "@/types/api";

interface Base64ImageProps {
  block: ContentBlock;
  alt?: string;
  className?: string;
}

export function Base64Image({ block, alt = "Image", className }: Base64ImageProps) {
  const src = useBlockDataUrl(block);
  const { ref, open, modal } = useGalleryImage<HTMLImageElement>(src, alt);
  if (!src) return null;
  return (
    <>
      <img
        ref={ref}
        src={src}
        alt={alt}
        className={className}
        onClick={(e) => { e.stopPropagation(); open(); }}
      />
      {modal}
    </>
  );
}
