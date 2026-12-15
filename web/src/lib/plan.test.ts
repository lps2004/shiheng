import { describe, expect, it } from "vitest";
import type { Plan, Recipe } from "../types";
import { buildPlanGrid, cellKey, totalSlots, uniqueRecipeCount } from "./plan";

const recipes: Recipe[] = [
  {
    id: "r1",
    name: "番茄炒蛋",
    cuisine: "chinese",
    slot: "main",
    time_minutes: 15,
    servings: 2,
    equipment: ["wok"],
    allergens: ["egg"],
  },
  {
    id: "r2",
    name: "米饭",
    cuisine: "chinese",
    slot: "staple",
    time_minutes: 30,
    servings: 2,
    equipment: ["rice_cooker"],
    allergens: [],
  },
];

const plan: Plan = {
  id: "p1",
  household_id: "h1",
  days: [
    {
      day: 1,
      items: [
        { meal: "breakfast", slot: "main", recipe_id: "r1", servings: 2, cost_cents: 500 },
        { meal: "breakfast", slot: "staple", recipe_id: "r2", servings: 2, cost_cents: 120 },
      ],
    },
    {
      day: 2,
      items: [
        { meal: "lunch", slot: "main", recipe_id: "r1", servings: 2, cost_cents: 500 },
      ],
    },
  ],
  status: "optimal",
  total_cost_cents: 1120,
  solve_ms: 42,
  version: 1,
  parent_plan_id: null,
  grocery: null,
  created_at: "2026-12-15T00:00:00Z",
};

describe("plan grid", () => {
  it("maps recipe ids to names by day/meal/slot", () => {
    const grid = buildPlanGrid(plan, recipes);
    expect(grid[cellKey(1, "breakfast", "main")]?.recipeName).toBe("番茄炒蛋");
    expect(grid[cellKey(2, "lunch", "main")]?.costCents).toBe(500);
    expect(grid[cellKey(2, "dinner", "main")]).toBeUndefined();
  });

  it("counts unique recipes and slots", () => {
    expect(uniqueRecipeCount(plan)).toBe(2);
    expect(totalSlots(plan)).toBe(3);
  });
});