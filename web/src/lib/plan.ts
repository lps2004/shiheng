import type { MealType, Plan, Recipe, SlotType } from "../types";

export const MEALS: MealType[] = ["breakfast", "lunch", "dinner"];
export const SLOTS: SlotType[] = ["main", "side", "staple"];

export const MEAL_LABELS: Record<MealType, string> = {
  breakfast: "早餐",
  lunch: "午餐",
  dinner: "晚餐",
};

export const SLOT_LABELS: Record<SlotType, string> = {
  main: "主菜",
  side: "配菜",
  staple: "主食",
};

export interface GridCell {
  recipeId: string;
  recipeName: string;
  servings: number;
  costCents: number;
}

export type PlanGrid = Record<string, GridCell>;

export function buildPlanGrid(plan: Plan, recipes: Recipe[]): PlanGrid {
  const names = new Map(recipes.map((recipe) => [recipe.id, recipe.name]));
  const grid: PlanGrid = {};
  for (const day of plan.days) {
    for (const item of day.items) {
      grid[`${day.day}-${item.meal}-${item.slot}`] = {
        recipeId: item.recipe_id,
        recipeName: names.get(item.recipe_id) ?? item.recipe_id,
        servings: item.servings,
        costCents: item.cost_cents,
      };
    }
  }
  return grid;
}

export function cellKey(day: number, meal: MealType, slot: SlotType): string {
  return `${day}-${meal}-${slot}`;
}

export function uniqueRecipeCount(plan: Plan): number {
  return new Set(plan.days.flatMap((day) => day.items.map((item) => item.recipe_id))).size;
}

export function totalSlots(plan: Plan): number {
  return plan.days.reduce((sum, day) => sum + day.items.length, 0);
}