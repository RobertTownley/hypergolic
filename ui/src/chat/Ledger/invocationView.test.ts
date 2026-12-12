import { describe, expect, it } from "vitest";
import type { ToolInvocation } from "@/types/api";
import { approvalOf, durationOf, formatDuration, paramChips, tally, titleOf } from "./invocationView";

const inv = (overrides: Partial<ToolInvocation> = {}): ToolInvocation => ({
  id: "i1", parent_tool_use_id: "t1", tool_name: "gh", params: {}, status: "ok",
  exit_code: 0, started_at: "2025-01-01T00:00:00.000Z", finished_at: "2025-01-01T00:00:00.800Z",
  stdout: "", stderr: "", stdout_size: 0, stderr_size: 0, decided_by: "policy", denial_reason: null,
  ...overrides,
});

describe("invocation view", () => {
  it("names an MCP call by server and tool, and chips its own arguments", () => {
    const taskwell = inv({
      tool_name: "mcp",
      params: {
        action: "exec", server: "taskwell", tool: "taskwell-update-page",
        arguments: { page_id: "0123456789abcdef0123456789abcdef", command: "update_properties", properties: '{"Status":"In Review"}' },
        literal: ["page_id"],
      },
    });
    expect(titleOf(taskwell)).toEqual({ name: "taskwell", detail: "taskwell-update-page" });
    expect(paramChips(taskwell).map((c) => [c.key, c.value])).toEqual([
      ["page_id", "0123456789abcdef0123456789abcdef"],
      ["command", "update_properties"],
      ["properties", '{"Status":"In Review"}'],
    ]);
  });

  it("shows a long or multi-line value as its size and drops unset ones", () => {
    const body = "## Summary\n" + "- a change\n".repeat(60);
    const chips = paramChips(inv({
      tool_name: "pull_request",
      params: { action: "publish", branch: "main", body, draft: null, labels: [] },
    }));
    expect(chips.map((c) => c.key)).toEqual(["action", "branch", "body"]);
    expect(chips[2]).toMatchObject({ blob: true, value: expect.stringMatching(/^~\d+ tok$/) });
  });

  it("reads timing and approval off the row", () => {
    expect(formatDuration(durationOf(inv()) as number)).toBe("800ms");
    expect(formatDuration(12_340)).toBe("12.3s");
    expect(approvalOf(inv())).toBeNull();
    expect(approvalOf(inv({ decided_by: "user" }))).toBe("approved · user");
    expect(approvalOf(inv({ status: "denied", decided_by: "policy" }))).toBe("denied · policy");
    expect(tally([inv(), inv({ status: "error" }), inv({ status: "denied" })])).toEqual({ total: 3, failed: 1, denied: 1 });
  });
});
