import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { ImageModal, type GalleryImage } from "@/modals/ImageModal";
import type { ContentBlock } from "@/types/api";

interface Entry extends GalleryImage {
  ref: RefObject<HTMLElement | null>;
}

interface GalleryContextValue {
  register: (id: string, entry: Entry) => () => void;
  open: (id: string) => void;
}

const GalleryContext = createContext<GalleryContextValue | null>(null);

function byDocumentOrder(a: Entry, b: Entry) {
  return a.ref.current!.compareDocumentPosition(b.ref.current!) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
}

export function ImageGalleryProvider({ children }: { children: ReactNode }) {
  const entries = useRef(new Map<string, Entry>());
  const [view, setView] = useState<{ images: GalleryImage[]; index: number } | null>(null);

  const value = useMemo<GalleryContextValue>(
    () => ({
      register: (id, entry) => {
        entries.current.set(id, entry);
        return () => entries.current.delete(id);
      },
      open: (id) => {
        const target = entries.current.get(id);
        if (!target) return;
        const ordered = [...entries.current.values()].filter((e) => e.ref.current?.isConnected).sort(byDocumentOrder);
        const seen = new Set<string>();
        const images: GalleryImage[] = [];
        for (const { src, alt } of ordered) {
          if (seen.has(src)) continue;
          seen.add(src);
          images.push({ src, alt });
        }
        const index = images.findIndex((i) => i.src === target.src);
        setView(index < 0 ? { images: [target], index: 0 } : { images, index });
      },
    }),
    [],
  );

  const close = useCallback(() => setView(null), []);

  return (
    <GalleryContext.Provider value={value}>
      {children}
      {view && <ImageModal images={view.images} startIndex={view.index} onClose={close} />}
    </GalleryContext.Provider>
  );
}

export function useGalleryImage<T extends HTMLElement>(src: string | null, alt: string) {
  const gallery = useContext(GalleryContext);
  const id = useId();
  const ref = useRef<T>(null);
  const [soloOpen, setSoloOpen] = useState(false);

  useEffect(() => {
    if (!gallery || !src) return;
    return gallery.register(id, { src, alt, ref });
  }, [gallery, id, src, alt]);

  const open = useCallback(() => (gallery ? gallery.open(id) : setSoloOpen(true)), [gallery, id]);
  const closeSolo = useCallback(() => setSoloOpen(false), []);

  const modal = soloOpen && src ? <ImageModal images={[{ src, alt }]} onClose={closeSolo} /> : null;
  return { ref, open, modal };
}

export function useBlockDataUrl(block: ContentBlock) {
  // Screenshots run to hundreds of KB of base64; rebuilding the data URL on
  // every render reallocates that string and hands <img> a new src each time.
  return useMemo(
    () => (block.source ? `data:${block.source.media_type};base64,${block.source.data}` : null),
    [block.source],
  );
}
