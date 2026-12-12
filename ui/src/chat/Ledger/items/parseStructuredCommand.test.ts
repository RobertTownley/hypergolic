import { describe, it, expect } from "vitest";
import { parseStructuredCommand } from "./parseStructuredCommand";

describe("parseStructuredCommand", () => {
  it("parses single-quoted JSON CLI invocations and flags prod environments", () => {
    const cmd = `fleet_exec '{"env":"prod","cluster":"acme-prod-1","args":["run","web","--","python","backfill.py"],"timeout":300}'`;
    expect(parseStructuredCommand(cmd)).toEqual({
      command: "fleet_exec",
      isProd: true,
      pills: [
        { key: "env", value: "prod", danger: true },
        { key: "cluster", value: "acme-prod-1", danger: true },
        { key: "timeout", value: "300", danger: false },
      ],
      execLine: "run web -- python backfill.py",
    });
  });

  it("flags environment=production as prod", () => {
    const parsed = parseStructuredCommand(`deploy '{"environment":"production","version":"v1.3.0"}'`);
    expect(parsed?.isProd).toBe(true);
    expect(parsed?.pills[0]).toEqual({ key: "environment", value: "production", danger: true });
  });

  it("does not flag non-prod clusters as prod", () => {
    const cmd = `fleet_exec '{"env":"nonprod","cluster":"acme-staging-west","args":["status","web"]}'`;
    const parsed = parseStructuredCommand(cmd);
    expect(parsed?.isProd).toBe(false);
    expect(parsed?.execLine).toBe("status web");
  });

  it("returns null when any field cannot be represented without omission", () => {
    const longSql = "SELECT * FROM users WHERE account_status = 'active' AND created_at > '2025-01-01'";
    expect(parseStructuredCommand(`db_query '${JSON.stringify({ env: "prod", sql: longSql })}'`)).toBeNull();
    expect(parseStructuredCommand(`api_call '{"env":"prod","payload":{"nested":true}}'`)).toBeNull();
    expect(parseStructuredCommand(`api_call '{"env":"prod","filter":null}'`)).toBeNull();
  });

  it("returns null for plain shell commands", () => {
    expect(parseStructuredCommand("rg -n foo bar")).toBeNull();
    expect(parseStructuredCommand("echo hello")).toBeNull();
  });
});
