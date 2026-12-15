export type MealType = "breakfast" | "lunch" | "dinner";
export type SlotType = "main" | "side" | "staple";

export interface HouseholdSummary {
  id: string;
  name: string;
  members: number;
  weekly_budget_cny: number;
  inventory_lots: number;
}

export interface Member {
  id: string;
  name: string;
  age: number;
  sex: "male" | "female";
  allergies: string[];
  diet_pattern: string;
}

export interface HouseholdDetail {
  id: string;
  name: string;
  members: Member[];
  weekly_budget_cny: number;
  equipment: string[];
  max_cook_minutes: number;
  currency: string;
}

export interface Recipe {
  id: string;
  name: string;
  cuisine: "chinese" | "western";
  slot: SlotType;
  time_minutes: number;
  servings: number;
  equipment: string[];
  allergens: string[];
}

export interface PlanItem {
  meal: MealType;
  slot: SlotType;
  recipe_id: string;
  servings: number;
  cost_cents: number;
}

export interface PlanDay {
  day: number;
  items: PlanItem[];
}

export interface GroceryItem {
  food_id: string;
  name: string;
  category: string;
  required_g: number;
  stock_g: number;
  stock_used_g: number;
  stock_left_g: number;
  purchase_g: number;
  pack_count: number;
  pack_size_g: number;
  pack_price_cents: number;
  cost_cents: number;
  waste_g: number;
}

export interface GroceryList {
  items: GroceryItem[];
  total_cost_cents: number;
  budget_cents: number;
  within_budget: boolean;
  currency: string;
}

export interface Plan {
  id: string;
  household_id: string;
  days: PlanDay[];
  status: "optimal" | "feasible";
  total_cost_cents: number;
  solve_ms: number;
  version: number;
  parent_plan_id: string | null;
  grocery: GroceryList | null;
  created_at: string;
}

export interface PlanSummary {
  id: string;
  household_id: string;
  version: number;
  parent_plan_id: string | null;
  status: "optimal" | "feasible";
  total_cost_cny: number;
  solve_ms: number;
  created_at: string;
}

export interface AIResultMeta {
  run_id: string;
  source: "llm" | "fallback";
  fallback_reason: string | null;
  latency_ms: number;
  model: string;
  prompt_tokens: number | null;
  completion_tokens: number | null;
}

export interface CritiqueIssue {
  code: string;
  severity: "low" | "medium" | "high";
  day: number | null;
  message: string;
  suggestion: string;
}

export interface Critique {
  summary: string;
  issues: CritiqueIssue[];
  confidence: number;
}

export interface CritiqueResult {
  critique: Critique;
  meta: AIResultMeta;
}

export interface ExplanationResult {
  text: string;
  meta: AIResultMeta;
}

export interface ImprovementResult {
  applied: boolean;
  reason: string;
  excluded_recipe_ids: string[];
  frozen_days: number[];
  new_plan_id: string | null;
  changed_items: number;
  meta: AIResultMeta;
}

export interface AIRun {
  id: string;
  plan_id: string;
  kind: "critique" | "explanation" | "improvement";
  model: string;
  prompt_version: string;
  latency_ms: number;
  source: "llm" | "fallback";
  fallback_reason: string | null;
  output: Record<string, unknown>;
  created_at: string;
}