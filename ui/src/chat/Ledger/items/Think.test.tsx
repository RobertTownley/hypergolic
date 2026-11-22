import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { Think } from "./Think";

vi.mock("@/chat/MarkdownContent", () => ({
  MarkdownContent: ({ text }: { text: string }) => <div data-testid="md">{text}</div>,
}));

const long = Array.from({ length: 40 }, (_, i) => `line ${i}`).join("\n");

const box = (container: HTMLElement) => container.querySelector<HTMLElement>("[style*='--sb-lines']");

describe("Think", () => {
  it("folds to its concluding sentence on one line with a token estimate", () => {
    render(<Think text={"I need the base URLs first. Then check the registry."} />);
    const line = screen.getByRole("button");
    expect(line.textContent).toContain("Then check the registry.");
    expect(line.textContent).toMatch(/~\d+ tok/);
    expect(screen.queryByTestId("md")).toBeNull();
  });

  it("opens into a bounded box holding the whole reasoning", () => {
    const { container } = render(<Think text={long} />);
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByTestId("md").textContent).toBe(long);
    expect(Number(box(container)!.style.getPropertyValue("--sb-lines"))).toBeGreaterThan(6);
  });

  it("streams live inside a frosted tail viewport with token estimate and expands on click", () => {
    const { container } = render(<Think text={long} live />);
    const head = screen.getByRole("button", { expanded: false });
    expect(head.textContent).toContain("Thinking");
    expect(head.textContent).toMatch(/~\d+ tok/);
    expect(screen.queryByTestId("md")).toBeNull();

    fireEvent.click(head);
    expect(screen.getByTestId("md").textContent).toBe(long);
    expect(box(container)).not.toBeNull();
  });
});
