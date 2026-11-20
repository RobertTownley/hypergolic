import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { WorkingHoursModal } from "./WorkingHoursModal";

function renderModal() {
  const onCancel = vi.fn();
  const onOverride = vi.fn();
  render(<WorkingHoursModal message="No agents before noon" onCancel={onCancel} onOverride={onOverride} />);
  return { onCancel, onOverride };
}

describe("WorkingHoursModal", () => {
  it("shows the configured message", () => {
    renderModal();
    expect(screen.getByText("No agents before noon")).toBeInTheDocument();
  });

  it("calls onOverride when Override is clicked", () => {
    const { onCancel, onOverride } = renderModal();
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    expect(onOverride).toHaveBeenCalledOnce();
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("calls onCancel when Cancel is clicked", () => {
    const { onCancel, onOverride } = renderModal();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledOnce();
    expect(onOverride).not.toHaveBeenCalled();
  });
});
