import { fireEvent, render, screen } from "@testing-library/react";
import { Provider } from "react-redux";
import { describe, expect, it, vi } from "vitest";
import { createTestStore } from "@/test/fixtures";
import { AnalyticsPanel } from "./AnalyticsPanel";

vi.mock("./UsageView", () => ({ UsageView: () => <div data-testid="usage" /> }));
vi.mock("./performance/PerformanceView", () => ({
  PerformanceView: () => <div data-testid="performance" />,
}));

describe("AnalyticsPanel", () => {
  it("opens on usage and switches to performance", () => {
    const store = createTestStore();
    render(
      <Provider store={store}>
        <AnalyticsPanel />
      </Provider>,
    );
    expect(screen.getByTestId("usage")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Performance & Observability/ }));
    expect(screen.getByTestId("performance")).toBeInTheDocument();
    expect(screen.queryByTestId("usage")).not.toBeInTheDocument();
  });

  it("toggles full width mode on wide viewports", () => {
    const prevWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { value: 1600, configurable: true });
    try {
      const store = createTestStore();
      render(
        <Provider store={store}>
          <AnalyticsPanel />
        </Provider>,
      );
      fireEvent.click(screen.getByRole("button", { name: /Full width/i }));
      expect(store.getState().ui.analyticsExpanded).toBe(true);
      expect(screen.getByRole("button", { name: /Split view/i })).toBeInTheDocument();
    } finally {
      Object.defineProperty(window, "innerWidth", { value: prevWidth, configurable: true });
    }
  });

  it("hides full width toggle in compact layout", () => {
    const prevWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
    try {
      const store = createTestStore();
      render(
        <Provider store={store}>
          <AnalyticsPanel />
        </Provider>,
      );
      expect(screen.queryByRole("button", { name: /Full width/i })).not.toBeInTheDocument();
    } finally {
      Object.defineProperty(window, "innerWidth", { value: prevWidth, configurable: true });
    }
  });
});
