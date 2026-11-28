// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CopyButton } from "./CopyButton";
import { StatTile } from "./StatTile";
import { SummaryCard } from "./SummaryCard";

afterEach(cleanup);

it("StatTile shows label, value and sub; zero is muted", () => {
  const { container, rerender } = render(<StatTile label="Failed" value={0} sub="of 12" />);
  const tile = container.querySelector(".ui-stat")!;
  expect(tile.textContent).toContain("Failed");
  expect(tile.textContent).toContain("of 12");
  expect(container.querySelector(".ui-stat-value")!.classList.contains("ui-zero")).toBe(true);
  rerender(<StatTile label="Failed" value={3} />);
  expect(container.querySelector(".ui-stat-value")!.classList.contains("ui-zero")).toBe(false);
});

it("SummaryCard renders a small title, big value and muted sub, zero muted", () => {
  const { container } = render(<SummaryCard title="Cost" value="0" sub="estimated" />);
  expect(screen.getByText("Cost").classList.contains("ui-summary-title")).toBe(true);
  expect(container.querySelector(".ui-summary-value")!.classList.contains("ui-zero")).toBe(true);
  expect(screen.getByText("estimated").classList.contains("ui-summary-sub")).toBe(true);
});

it("CopyButton writes the value to the clipboard and shows Copied", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  render(<CopyButton value="run-123" />);
  const button = screen.getByRole("button", { name: "Copy" });
  expect(button.textContent).not.toContain("run-123");
  await act(async () => { fireEvent.click(button); });
  expect(writeText).toHaveBeenCalledWith("run-123");
  expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy();
});
