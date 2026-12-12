import { useMemo } from "react";
import { useAppSelector } from "@/store";
import { commentsToAnnotations, type ReviewComment } from "@/store/reviewSlice";
import type { ReviewThread } from "@/api/reviewQuestions";
import type { Annotation } from "@/types/api";

const EMPTY_COMMENTS: ReviewComment[] = [];
const EMPTY_THREADS: ReviewThread[] = [];

export interface ReviewDenial {
  annotations: Annotation[] | undefined;
  reason: (typed?: string) => string | undefined;
}

export function useReviewDenial(
  sessionId: string,
  requestId?: string | null,
): ReviewDenial {
  const comments = useAppSelector(
    (s) => s.review.bySession[sessionId]?.comments ?? EMPTY_COMMENTS,
  );
  const rawThreads = useAppSelector(
    (s) => s.review.bySession[sessionId]?.threads ?? EMPTY_THREADS,
  );
  const overallNote = useAppSelector(
    (s) => s.review.bySession[sessionId]?.overallNote ?? "",
  );
  return useMemo(() => {
    const threads =
      requestId === null
        ? EMPTY_THREADS
        : requestId !== undefined
          ? rawThreads.filter((t) => t.request_id === requestId)
          : rawThreads;
    const annotations = commentsToAnnotations(comments);
    return {
      annotations,
      reason: (typed?: string) =>
        [typed?.trim(), overallNote.trim()].filter(Boolean).join("\n\n") ||
        (annotations
          ? "See inline review comments."
          : threads.length > 0
            ? "See review Q&A threads."
            : undefined),
    };
  }, [comments, rawThreads, requestId, overallNote]);
}
