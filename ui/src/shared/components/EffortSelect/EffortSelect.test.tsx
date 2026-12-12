import { describe, expect, it, vi } from "vitest";
import { fireEvent, render } from "@testing-library/react";
import { EffortSelect } from "./EffortSelect";

describe("EffortSelect", () => {
  it("renders nothing when supportedEfforts is empty", () => {
    const { container } = render(
      <EffortSelect value={null} supportedEfforts={[]} onChange={vi.fn()} />,
    );
    expect(container.firstChild).toBeNull();
  });

  it("shows Default or model default when value is null, and selects a level", () => {
    const onChange = vi.fn();
    const { getByLabelText, getByText, rerender } = render(
      <EffortSelect
        value={null}
        supportedEfforts={["low", "medium", "high"]}
        defaultEffort="medium"
        onChange={onChange}
      />,
    );

    const trigger = getByLabelText("Reasoning effort");
    expect(trigger.textContent).toContain("Medium");

    fireEvent.click(trigger);
    expect(getByText("(Medium)")).toBeDefined();

    fireEvent.click(getByText("High"));
    expect(onChange).toHaveBeenCalledWith("high");

    rerender(
      <EffortSelect
        value="high"
        supportedEfforts={["low", "medium", "high"]}
        onChange={onChange}
      />,
    );
    expect(getByLabelText("Reasoning effort").textContent).toContain("High");
  });

  it("navigates with keyboard and stops Escape/Enter from bubbling when open", () => {
    const onChange = vi.fn();
    const parentKeyDown = vi.fn();
    const { getByLabelText } = render(
      <div onKeyDown={parentKeyDown}>
        <EffortSelect
          value={null}
          supportedEfforts={["low", "medium", "high"]}
          onChange={onChange}
        />
      </div>,
    );

    const trigger = getByLabelText("Reasoning effort");
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "Enter" });

    expect(onChange).toHaveBeenCalledWith("low");
    expect(parentKeyDown).not.toHaveBeenCalled();
  });
});
