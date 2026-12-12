import { useCallback, useEffect, useRef, useState } from "react";
import { cx } from "@/utils/cx";
import styles from "./ResizeHandle.module.css";

interface ResizeHandleProps {
  width: number;
  minWidth: number;
  maxWidth: number;
  onResize: (width: number) => void;
  onReset: () => void;
}

const KEYBOARD_STEP = 24;

export function ResizeHandle({
  width,
  minWidth,
  maxWidth,
  onResize,
  onReset,
}: ResizeHandleProps) {
  const [dragging, setDragging] = useState(false);
  const startX = useRef(0);
  const startWidth = useRef(width);

  useEffect(() => {
    if (!dragging) return;

    const handleMove = (e: PointerEvent) => {
      onResize(startWidth.current + (e.clientX - startX.current));
    };

    const handleUp = () => {
      setDragging(false);
    };

    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
    window.addEventListener("pointercancel", handleUp);

    return () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
      window.removeEventListener("pointercancel", handleUp);
    };
  }, [dragging, onResize]);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      startX.current = e.clientX;
      startWidth.current = width;
      setDragging(true);
    },
    [width],
  );

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLDivElement>) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        onResize(width + KEYBOARD_STEP);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        onResize(width - KEYBOARD_STEP);
      } else if (e.key === "Enter" || e.key === "Home") {
        e.preventDefault();
        onReset();
      }
    },
    [width, onResize, onReset],
  );

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize workspace panel"
      aria-valuenow={width}
      aria-valuemin={minWidth}
      aria-valuemax={maxWidth}
      tabIndex={0}
      title="Drag to resize · Double-click to reset"
      className={cx(styles.handle, dragging && styles.dragging)}
      onPointerDown={handlePointerDown}
      onDoubleClick={onReset}
      onKeyDown={handleKeyDown}
    />
  );
}
