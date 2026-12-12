import { getJson, jsonBody } from "./http";

const BASE = "/api/sessions";

export interface ReviewThreadItem {
  id: string;
  kind: "question" | "answer" | "comment";
  text: string;
  created_at: string;
}

export interface ReviewThread {
  id: string;
  request_id: string;
  child_session_id: string;
  path: string | null;
  line: number | null;
  side: "old" | "new" | null;
  items: ReviewThreadItem[];
}

export interface AskReviewQuestionInput {
  request_id: string;
  question: string;
  path?: string | null;
  line?: number | null;
  side?: "old" | "new" | null;
  diff_context?: string | null;
}

export async function fetchReviewThreads(
  sessionId: string,
  requestId: string,
): Promise<ReviewThread[]> {
  const q = `?request_id=${encodeURIComponent(requestId)}`;
  return getJson(
    `${BASE}/${encodeURIComponent(sessionId)}/review-questions${q}`,
    "Failed to fetch review questions",
  );
}

export async function askReviewQuestion(
  sessionId: string,
  input: AskReviewQuestionInput,
): Promise<ReviewThread> {
  return getJson(
    `${BASE}/${encodeURIComponent(sessionId)}/review-questions`,
    "Failed to ask question",
    jsonBody(input),
  );
}

export async function askFollowupQuestion(
  sessionId: string,
  threadId: string,
  question: string,
): Promise<ReviewThread> {
  return getJson(
    `${BASE}/${encodeURIComponent(sessionId)}/review-questions/${encodeURIComponent(threadId)}/ask`,
    "Failed to ask follow-up question",
    jsonBody({ question }),
  );
}

export async function addReviewThreadComment(
  sessionId: string,
  threadId: string,
  text: string,
): Promise<ReviewThread> {
  return getJson(
    `${BASE}/${encodeURIComponent(sessionId)}/review-questions/${encodeURIComponent(threadId)}/comments`,
    "Failed to add thread comment",
    jsonBody({ text }),
  );
}

export async function removeReviewThreadComment(
  sessionId: string,
  threadId: string,
  commentId: string,
): Promise<ReviewThread> {
  return getJson(
    `${BASE}/${encodeURIComponent(sessionId)}/review-questions/${encodeURIComponent(threadId)}/comments/${encodeURIComponent(commentId)}`,
    "Failed to remove thread comment",
    { method: "DELETE" },
  );
}
