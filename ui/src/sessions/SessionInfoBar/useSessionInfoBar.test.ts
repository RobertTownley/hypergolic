import { describe, it, expect } from "vitest";
import { sessionTotals } from "./useSessionInfoBar";

const models = [
  {
    key: "opus",
    label: "Claude Opus",
    provider: "Anthropic",
    pricing: { input: 5, output: 25, cache_write: 6.25, cache_read: 0.5 },
    is_default: true,
  },
];

const messages = [
  { usage: { input_tokens: 1_000_000, output_tokens: 1_000_000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } },
];

describe("sessionTotals", () => {
  it("prices a configured model and shows its label", () => {
    const totals = sessionTotals(messages, "opus", models);
    expect(totals.totalCost).toBe(30);
    expect(totals.modelLabel).toBe("Claude Opus");
  });

  it("prices an unknown model at $0 and labels it with its key", () => {
    const totals = sessionTotals(messages, "retired", models);
    expect(totals.totalCost).toBe(0);
    expect(totals.inputTokens).toBe(1_000_000);
    expect(totals.modelLabel).toBe("retired");
  });
});
