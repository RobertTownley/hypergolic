import type { InvocationStatus, ToolInvocation } from "@/types/api";
import { formatBytes } from "./callPreview";

export interface ParamChip {
  key: string;
  value: string;
  blob: boolean;
}

const INLINE_CHARS = 48;

const isEmpty = (v: unknown) =>
  v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0) ||
  (typeof v === "object" && !Array.isArray(v) && Object.keys(v as object).length === 0);

function asText(v: unknown): string {
  return typeof v === "string" ? v : JSON.stringify(v);
}

export function lineCount(text: string): number {
  return text ? text.replace(/\n$/, "").split("\n").length : 0;
}

export function sizeOf(text: string): string {
  const lines = lineCount(text);
  return lines > 1 ? `${formatBytes(text.length)} · ${lines} lines` : formatBytes(text.length);
}

function chipOf(key: string, value: unknown): ParamChip {
  const text = asText(value);
  if (text.length > INLINE_CHARS || text.includes("\n")) return { key, value: sizeOf(text), blob: true };
  return { key, value: text, blob: false };
}

export function paramChips(inv: ToolInvocation): ParamChip[] {
  return paramEntries(inv)
    .filter(([, v]) => !isEmpty(v))
    .map(([k, v]) => chipOf(k, v));
}

export function paramEntries(inv: ToolInvocation): [string, unknown][] {
  const { params } = inv;
  if (inv.tool_name === "mcp" && typeof params.arguments === "object" && params.arguments) {
    return Object.entries(params.arguments as Record<string, unknown>);
  }
  return Object.entries(params);
}

export function titleOf(inv: ToolInvocation): { name: string; detail?: string } {
  const { params } = inv;
  if (inv.tool_name === "mcp" && typeof params.tool === "string") {
    const server = typeof params.server === "string" ? params.server : undefined;
    const action = params.action !== "exec" && typeof params.action === "string" ? ` ${params.action}` : "";
    return { name: server ?? "mcp", detail: `${params.tool}${action}` };
  }
  return { name: inv.tool_name };
}

export function durationOf(inv: ToolInvocation, now = Date.now()): number | null {
  const start = Date.parse(inv.started_at);
  if (!Number.isFinite(start)) return null;
  const end = inv.finished_at ? Date.parse(inv.finished_at) : now;
  return Math.max(0, end - start);
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.floor(ms / 60_000)}m ${String(Math.round((ms % 60_000) / 1000)).padStart(2, "0")}s`;
}

export const isLive = (status: InvocationStatus) => status === "running" || status === "awaiting_approval";

export function approvalOf(inv: ToolInvocation): string | null {
  if (inv.status === "denied") return inv.decided_by ? `denied · ${inv.decided_by}` : "denied";
  if (inv.status === "awaiting_approval") return "awaiting approval";
  if (inv.decided_by === "user" || inv.decided_by === "parent") return `approved · ${inv.decided_by}`;
  return null;
}

export interface CallTally {
  total: number;
  failed: number;
  denied: number;
}

export function tally(invocations: ToolInvocation[]): CallTally {
  return {
    total: invocations.length,
    failed: invocations.filter((i) => i.status === "error").length,
    denied: invocations.filter((i) => i.status === "denied").length,
  };
}
