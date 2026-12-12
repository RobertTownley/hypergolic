import type { ReviewThreadItem } from "@/api/reviewQuestions";
import type { Message } from "@/types/api";

const CONVERSATION_SUMMARY_PREFIX = "[Conversation Summary]";

export function extractMessageText(msg: Message): string {
  return msg.content
    .filter((b) => b.type === "text" && typeof b.text === "string" && b.text.trim())
    .map((b) => b.text!.trim())
    .join("\n\n");
}

export function findUnansweredQuestion(items: ReviewThreadItem[]): ReviewThreadItem | null {
  let lastQ = -1;
  for (let i = 0; i < items.length; i++) {
    if (items[i].kind === "question") lastQ = i;
  }
  if (lastQ < 0) return null;
  if (items.slice(lastQ + 1).some((it) => it.kind === "answer")) {
    return null;
  }
  return items[lastQ];
}

export function sliceMessagesAfterQuestion(
  sessionMessages: Message[],
  question: ReviewThreadItem,
  items: ReviewThreadItem[],
): Message[] {
  const qIdx = sessionMessages.findIndex((m) => m.id === question.id);
  if (qIdx >= 0) {
    return sessionMessages.slice(qIdx + 1);
  }
  const answeredIds = new Set(
    items.filter((it) => it.kind === "answer").map((it) => it.id),
  );
  return sessionMessages.filter(
    (m) => !answeredIds.has(m.id) && m.created_at >= question.created_at,
  );
}

function isFollowedByConversationSummary(messages: Message[], idx: number): boolean {
  const next = messages[idx + 1];
  return (
    !!next &&
    next.role === "user" &&
    extractMessageText(next).startsWith(CONVERSATION_SUMMARY_PREFIX)
  );
}

function isTruncationSummaryReply(messages: Message[], idx: number): boolean {
  return messages[idx].truncated === true || isFollowedByConversationSummary(messages, idx);
}

export function findLatestCompletedAnswer(messagesAfterQuestion: Message[]): Message | null {
  for (let i = messagesAfterQuestion.length - 1; i >= 0; i--) {
    const msg = messagesAfterQuestion[i];
    if (
      msg.role === "assistant" &&
      msg.stop_reason === "end_turn" &&
      !isTruncationSummaryReply(messagesAfterQuestion, i) &&
      extractMessageText(msg)
    ) {
      return msg;
    }
  }
  return null;
}

export function findLiveAssistantText(
  messagesAfterQuestion: Message[],
  isBusy: boolean,
): string {
  for (let i = messagesAfterQuestion.length - 1; i >= 0; i--) {
    const msg = messagesAfterQuestion[i];
    if (msg.role !== "assistant") continue;
    if (isTruncationSummaryReply(messagesAfterQuestion, i)) continue;
    const stop = msg.stop_reason;
    if (stop === "error" || stop === "refusal" || stop === "interrupted") continue;
    if (!isBusy && stop !== "end_turn") continue;
    const text = extractMessageText(msg);
    if (text) return text;
  }
  return "";
}

export function findPersistedTurnError(messagesAfterQuestion: Message[]): string | null {
  for (let i = messagesAfterQuestion.length - 1; i >= 0; i--) {
    const msg = messagesAfterQuestion[i];
    if (msg.role === "assistant" && msg.stop_reason === "error") {
      return extractMessageText(msg) || "Agent failed to answer this question.";
    }
  }
  return null;
}

export function hasInterruptedTurnMarker(messagesAfterQuestion: Message[]): boolean {
  for (let i = messagesAfterQuestion.length - 1; i >= 0; i--) {
    const msg = messagesAfterQuestion[i];
    if (msg.role === "assistant" && msg.stop_reason === "interrupted") {
      return true;
    }
    if (
      msg.role === "user" &&
      msg.content.some(
        (b) =>
          b.type === "tool_result" &&
          b.is_error === true &&
          b.content?.some((sub) => sub.type === "text" && sub.text === "Interrupted by user"),
      )
    ) {
      return true;
    }
  }
  return false;
}
