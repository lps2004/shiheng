import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Plan } from "../types";
import SummaryStats from "./SummaryStats";

const plan: Plan = {
  id: "p1",
  household_id: "h1",
  days: [
    {
      day: 1,
      items: [
        { meal: "breakfast", slot: "main", recipe_id: "r1", servings: 2, cost_cents: 500 },
      ],
    },
  ],
  status: "optimal",
  total_cost_cents: 500,
  solve_ms: 42,
  version: 1,
  parent_plan_id: null,
  grocery: null,
  created_at: "2026-12-15T00:00:00Z",
};

describe("SummaryStats", () => {
  it("shows cost, solving time and recipe density", () => {
    render(<SummaryStats plan={plan} />);
    expect(screen.getByText("¥5.00")).toBeInTheDocument();
    expect(screen.getByText("42 ms")).toBeInTheDocument();
    expect(screen.getByText("1 / 1")).toBeInTheDocument();
  });
});