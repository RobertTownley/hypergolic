import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { ToolParams } from "./ToolParams";

describe("ToolParams", () => {
  it("renders enum values for a nullable enum (anyOf enum + null)", () => {
    render(
      <ToolParams
        schema={{
          properties: {
            model: {
              anyOf: [
                { enum: ["haiku", "sonnet", "opus", "fable"], type: "string" },
                { type: "null" },
              ],
              description: "Defaults to your model",
            },
          },
        }}
      />,
    );
    expect(
      screen.getByText('"haiku" | "sonnet" | "opus" | "fable"'),
    ).toBeTruthy();
  });

  it("renders enum values for a plain enum property", () => {
    render(
      <ToolParams
        schema={{
          required: ["role"],
          properties: {
            role: { enum: ["worker", "researcher"], type: "string" },
          },
        }}
      />,
    );
    expect(screen.getByText('"worker" | "researcher"')).toBeTruthy();
  });

  it("renders enum values for an array of enums", () => {
    render(
      <ToolParams
        schema={{
          properties: {
            ids: { type: "array", items: { enum: ["a", "b"], type: "string" } },
          },
        }}
      />,
    );
    expect(screen.getByText('("a" | "b")[]')).toBeTruthy();
  });
});
