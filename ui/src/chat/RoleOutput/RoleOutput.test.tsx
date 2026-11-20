import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { RoleOutputSpec } from "@/types/api";
import {
  RoleOutput,
  extractStreamingPreview,
  parseStructuredOutput,
  registerOutputRenderer,
} from "./index";

const CHAT_SPEC: RoleOutputSpec = {
  renderer: "chat",
  outcomes: {
    respond: {
      label: "Reply",
      terminal: false,
      tone: "neutral",
      fields: [
        { name: "message", component: "markdown" },
        { name: "options", component: "chips", optional: true, hide_empty: true },
      ],
    },
    done: {
      label: "Done",
      terminal: true,
      tone: "success",
      fields: [
        { name: "summary", component: "markdown" },
        { name: "files", component: "file_list", label: "Files", optional: true, hide_empty: true },
      ],
    },
  },
};

const REVIEW_SPEC: RoleOutputSpec = {
  renderer: "review",
  outcomes: {
    request_changes: {
      label: "Request changes",
      terminal: true,
      tone: "danger",
      fields: [
        { name: "summary", component: "markdown" },
        {
          name: "blocking",
          component: "list",
          label: "Blocking",
          tone: "danger",
          hide_empty: true,
          item: {
            component: "record",
            fields: [
              { name: "location", component: "file_ref" },
              { name: "issue", component: "markdown" },
            ],
          },
        },
        {
          name: "suggestions",
          component: "list",
          label: "Suggestions",
          collapsible: true,
          hide_empty: true,
          item: {
            component: "record",
            fields: [
              { name: "location", component: "file_ref" },
              { name: "issue", component: "markdown" },
            ],
          },
        },
      ],
    },
  },
};

describe("parseOutput", () => {
  it("parses valid structured output matching role spec", () => {
    const parsed = parseStructuredOutput(
      JSON.stringify({ outcome: "respond", message: "Hello" }),
      CHAT_SPEC,
    );
    expect(parsed?.outcome).toBe("respond");
    expect(parsed?.outcomeSpec?.label).toBe("Reply");
  });

  it("returns null for plain text or unknown outcome when spec is provided", () => {
    expect(parseStructuredOutput("Just plain markdown", CHAT_SPEC)).toBeNull();
    expect(
      parseStructuredOutput(JSON.stringify({ outcome: "unknown", message: "x" }), CHAT_SPEC),
    ).toBeNull();
  });

  it("extracts streaming markdown with decoded escapes from partial JSON", () => {
    const preview = extractStreamingPreview(
      '{"outcome": "respond", "message": "Line 1\\nLine 2 \\"quoted\\" \\u0021',
      CHAT_SPEC,
    );
    expect(preview.isJson).toBe(true);
    expect(preview.outcome).toBe("respond");
    expect(preview.body).toBe('Line 1\nLine 2 "quoted" !');
  });

  it("passes plain text through unchanged during streaming", () => {
    const preview = extractStreamingPreview("Regular streaming prose", CHAT_SPEC);
    expect(preview.isJson).toBe(false);
    expect(preview.body).toBe("Regular streaming prose");
  });
});

describe("RoleOutput rendering", () => {
  it("renders chat respond seamlessly with clickable quick-reply chips", () => {
    const onQuickReply = vi.fn();
    render(
      <RoleOutput
        spec={CHAT_SPEC}
        onQuickReply={onQuickReply}
        text={JSON.stringify({
          outcome: "respond",
          message: "Pick a shortcut style:",
          options: ["Esc / Enter", "Cmd+Enter"],
        })}
      />,
    );
    expect(screen.getByText("Pick a shortcut style:")).toBeInTheDocument();
    expect(screen.queryByText("Reply")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Esc / Enter" }));
    expect(onQuickReply).toHaveBeenCalledWith("Esc / Enter");
  });

  it("renders review findings with collapsible suggestions", () => {
    render(
      <RoleOutput
        spec={REVIEW_SPEC}
        text={JSON.stringify({
          outcome: "request_changes",
          summary: "Modal Enter handler needs a focused-button guard",
          blocking: [{ location: "Modal.tsx:42", issue: "Enter triggers override while Cancel is focused" }],
          suggestions: [{ location: "Modal.tsx:10", issue: "Extract keydown hook" }],
        })}
      />,
    );
    expect(screen.getByText("Request changes")).toBeInTheDocument();
    expect(screen.getByText("Modal.tsx:42")).toBeInTheDocument();
    expect(screen.getByText("Enter triggers override while Cancel is focused")).toBeInTheDocument();
    expect(screen.queryByText("Modal.tsx:10")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Suggestions \(1\)/i }));
    expect(screen.getByText("Modal.tsx:10")).toBeInTheDocument();
  });

  it("renders arbitrary user-provided custom role output specs via composable blocks", () => {
    const customSpec: RoleOutputSpec = {
      outcomes: {
        audited: {
          label: "Audited",
          terminal: true,
          tone: "info",
          fields: [
            { name: "risk", component: "badge", label: "Risk", tones: { high: "danger" } },
            { name: "alert", component: "callout", tone: "warning" },
            { name: "metrics", component: "kv", label: "Metrics" },
            {
              name: "checks",
              component: "table",
              label: "Checks",
              fields: [
                { name: "name", component: "text", label: "Check" },
                { name: "file", component: "file_ref", label: "File" },
              ],
            },
          ],
        },
      },
    };
    render(
      <RoleOutput
        spec={customSpec}
        text={JSON.stringify({
          outcome: "audited",
          risk: "high",
          alert: "Missing rate limiter",
          metrics: [{ key: "endpoints", value: "12" }],
          checks: [{ name: "auth", file: "api/auth.py:18" }],
        })}
      />,
    );
    expect(screen.getByText("Audited")).toBeInTheDocument();
    expect(screen.getByText("high")).toBeInTheDocument();
    expect(screen.getByText("Missing rate limiter")).toBeInTheDocument();
    expect(screen.getByText("endpoints")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("api/auth.py:18")).toBeInTheDocument();
  });

  it("supports registering custom named renderers", () => {
    registerOutputRenderer("deploy_card", ({ parsed }) => (
      <div data-testid="custom-deploy">Deployed: {String(parsed.data.env)}</div>
    ));
    const deploySpec: RoleOutputSpec = {
      renderer: "deploy_card",
      outcomes: {
        deployed: { label: "Deployed", terminal: true, tone: "success", fields: [] },
      },
    };
    render(
      <RoleOutput
        spec={deploySpec}
        text={JSON.stringify({ outcome: "deployed", env: "production" })}
      />,
    );
    expect(screen.getByTestId("custom-deploy")).toHaveTextContent("Deployed: production");
  });

  it("falls back to markdown for plain historical messages", () => {
    render(<RoleOutput spec={CHAT_SPEC} text="Legacy **markdown** message" />);
    expect(screen.getByText("markdown")).toBeInTheDocument();
  });

  it("renders live streaming JSON cleanly without leaking raw braces", () => {
    render(
      <RoleOutput
        spec={CHAT_SPEC}
        live
        text='{"outcome": "done", "summary": "Finished implementing'
      />,
    );
    expect(screen.getByText("Done")).toBeInTheDocument();
    expect(screen.getByText("Finished implementing")).toBeInTheDocument();
  });
});
