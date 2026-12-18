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

export interface InventoryLot {
  food_id: string;
  grams: number;
  expires_in_days: number;
  note?: string | null;
}

export interface HouseholdDetail {
  id: string;
  name: string;
  members: Member[];
  weekly_budget_cny: number;
  equipment: string[];
  max_cook_minutes: number;
  currency: string;
  inventory: InventoryLot[];
}

export interface InventoryDraftItem {
  food_id: string;
  name: string;
  grams: number;
  confidence: number;
  requires_confirmation: boolean;
}

export interface InventoryPhotoDraft {
  id: string;
  household_id: string;
  schema_version: string;
  status: "awaiting_confirmation" | "confirmed" | "discarded";
  provider: string;
  model: string;
  prompt_version: string;
  confidence_threshold: number;
  latency_ms: number;
  image_sha256: string;
  image_mime: "image/jpeg" | "image/png" | "image/webp";
  image_bytes: number;
  items: InventoryDraftItem[];
  unknown_food_ids: string[];
  created_at: string;
  resolved_at: string | null;
}

export interface InventoryPhotoUpload {
  filename: string;
  mime_type: "image/jpeg" | "image/png" | "image/webp";
  image_base64: string;
}

export interface ConfirmInventoryItem {
  food_id: string;
  grams: number;
  expires_in_days: number;
  acknowledge_low_confidence: boolean;
}

export interface ConfirmInventoryPhotoRequest {
  items: ConfirmInventoryItem[];
}

export interface InventoryLotRecord {
  id: string;
  household_id: string;
  draft_id: string;
  food_id: string;
  name: string;
  grams: number;
  expires_in_days: number;
  source: "photo";
  created_at: string;
}

export interface InventoryPhotoConfirmResponse {
  draft: InventoryPhotoDraft;
  added_lots: InventoryLotRecord[];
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
  kind: "critique" | "explanation" | "improvement" | "rag";
  model: string;
  prompt_version: string;
  latency_ms: number;
  source: "llm" | "fallback";
  fallback_reason: string | null;
  output: Record<string, unknown>;
  created_at: string;
}

export interface Claim {
  text: string;
  citation_ids: string[];
}

export interface AnswerSection {
  title: string;
  claims: Claim[];
}

export interface Citation {
  id: string;
  type: "guideline";
  title: string;
  section: string;
  source: string;
  source_url: string;
  text: string;
}

export interface VerificationReport {
  raw_claims: number;
  kept_claims: number;
  dropped_claims: number;
  raw_citations: number;
  valid_citations: number;
  dropped_reasons: string[];
}

export interface RagAnswer {
  question: string;
  status: "answered" | "refused";
  sections: AnswerSection[];
  citations: Citation[];
  uncertainty: string[];
  refusal_reason: string | null;
  gap: string | null;
  sub_queries: string[];
  retrieval_rounds: number;
  retrieved_chunk_ids: string[];
  verification: VerificationReport | null;
  meta: AIResultMeta | null;
}

export type AllergenCode = "egg" | "fish" | "gluten" | "milk" | "shrimp" | "soy";
export type DietPatternCode = "omnivore" | "pescatarian" | "vegetarian" | "vegan";
export type EquipmentCode = "pot" | "rice_cooker" | "wok" | "oven";

export interface AllergyFinding {
  member_id: string | null;
  allergen: AllergenCode;
  confidence: number;
}

export interface ConstraintDraft {
  household_id: string;
  allergies: AllergyFinding[];
  unknown_allergens: string[];
  weekly_budget_cny: number | null;
  diet_pattern: DietPatternCode | null;
  equipment: EquipmentCode[] | null;
  max_cook_minutes: number | null;
  preferences: string[];
  confidence: Record<string, number>;
  missing_fields: string[];
  source: "llm" | "rule";
}

export interface ClarificationQuestion {
  question_id: string;
  field: string;
  question: string;
  options: string[];
  impact: "high" | "medium" | "low";
  round: number;
  reason: string;
}

export interface IntakeResult {
  status: "ready" | "needs_clarification" | "needs_form";
  round: number;
  draft: ConstraintDraft;
  questions: ClarificationQuestion[];
  guardrail_flags: string[];
  meta: AIResultMeta | null;
}

export interface ClarifyAnswer {
  question_id: string;
  answer: string;
}

export interface ClarifyPayload {
  household_id: string;
  draft: ConstraintDraft;
  questions: ClarificationQuestion[];
  answers: ClarifyAnswer[];
  round: number;
  guardrail_flags: string[];
  meta: AIResultMeta | null;
}

export interface CommitResult {
  household_id: string;
  base_household_id: string;
  name: string;
  members: number;
  weekly_budget_cny: number;
  equipment: string[];
  max_cook_minutes: number;
  allergies: Record<string, string[]>;
}

export interface CanteenSummary {
  id: string;
  name: string;
  diner_count: number;
  region: string;
  region_label: string;
  currency: string;
  days: number;
  meals: string[];
  budget_per_meal_cny: Record<string, number>;
  total_budget_cny: number;
  max_dish_per_week: number;
  max_cuisine_streak_days: number;
  synthetic: boolean;
  data_version: string;
}

export interface CanteenDetail extends CanteenSummary {
  meal_rules: Record<string, { min_dishes: number; max_dishes: number; required_slots: Record<string, number> }>;
  capacity: { meal_type: string; max_servings: number; labor_minutes: number; equipment: string[] }[];
  dish_count: number;
  standards_count: number;
}

export interface CanteenTaskView {
  id: string;
  canteen_id: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  kind?: "generate" | "recalculate";
  source_report_id?: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  report_id: string | null;
  error: string | null;
}

export interface CanteenReportSummary {
  id: string;
  canteen_id: string;
  status: "ok" | "infeasible" | "unknown";
  created_at: string;
  version: number;
  parent_report_id: string | null;
  published_at: string | null;
  locked: boolean;
  publication_note: string | null;
  total_cost_cents: number | null;
  total_budget_cents: number | null;
  budget_utilization: number | null;
  nutrition_pass_rate: number | null;
}

export interface MenuDishView {
  dish_id: string;
  name: string;
  slot: SlotType;
  cuisine: string;
  servings: number;
  cost_cents_per_serving: number;
  allergens: string[];
}

export interface MenuMealView {
  meal: MealType;
  dishes: MenuDishView[];
  cost_cents_per_serving: number;
  nutrition_per_serving: Record<string, number>;
}

export interface MenuDayView {
  day: number;
  meals: MenuMealView[];
  cost_cents: number;
}

export interface NutritionCheckView {
  day: number;
  meal: MealType;
  nutrient: string;
  actual: number;
  min_value: number | null;
  max_value: number | null;
  unit: string;
  passed: boolean;
}

export interface CapacityMealView {
  day: number;
  meal: MealType;
  dishes: number;
  servings: number;
  max_servings: number;
  labor_minutes: number;
  labor_capacity_minutes: number;
}

export interface PackagingView {
  food_id: string;
  name: string;
  required_g: number;
  pack_size_g: number;
  packs: number;
  purchase_g: number;
  waste_g: number;
  cost_cents: number;
}

export interface ConsistencyCheckView {
  name: string;
  passed: boolean;
  detail: string;
}

export interface CanteenReportSummaryBlock {
  days: number;
  diner_count: number;
  entries: number;
  unique_dishes: number;
  total_cost_cents: number;
  total_budget_cents: number;
  budget_utilization: number;
  per_diner_day_cost_cents: number;
  nutrition_checks: number;
  nutrition_passed: number;
  nutrition_pass_rate: number;
  capacity_checks: number;
  packaging_items: number;
  packaging_packs: number;
  packaging_cost_cents: number;
  waste_g: number;
  waste_rate: number;
}

export interface ConflictDiagnosis {
  solver_status: string;
  conflict_groups: string[];
  probes: Record<string, unknown>[];
  message: string;
}

export interface CanteenViolation {
  code: string;
  message: string;
  day: number | null;
  meal: string | null;
}

export interface CanteenCapacitySnapshot {
  meal_type: MealType;
  max_servings_per_hour: number;
  available_hours: number;
  labor_count: number;
}

export interface CanteenParameterSnapshot {
  total_budget_cny: string;
  budget_per_meal_cny: Record<string, string>;
  standards: Record<string, unknown>[];
  capacities: CanteenCapacitySnapshot[];
}

export interface CanteenAppliedAdjustment {
  kind: string;
  summary: string;
  [key: string]: unknown;
}

export interface CanteenRecalculationRequest {
  budget?: { total_budget_cny: string };
  capacities?: { meal_type: MealType; available_hours: number }[];
}

export type CanteenObjectiveMode = "feasible" | "cost";

export interface CanteenReport {
  id: string;
  canteen_id: string;
  canteen_name: string;
  status: "ok" | "infeasible" | "unknown";
  created_at: string;
  report_version: string;
  version: number;
  objective_mode: CanteenObjectiveMode;
  parent_report_id: string | null;
  published_at: string | null;
  locked: boolean;
  publication_note: string | null;
  adjustments: CanteenAppliedAdjustment[];
  parameters: CanteenParameterSnapshot | null;
  data_version: string;
  synthetic: boolean;
  solver_status: string;
  solve_ms: number;
  objective_millicents: number;
  summary: CanteenReportSummaryBlock | null;
  menu: MenuDayView[];
  nutrition_checks: NutritionCheckView[];
  capacity: CapacityMealView[];
  packaging: PackagingView[];
  violations: CanteenViolation[];
  consistency_checks: ConsistencyCheckView[];
  consistent: boolean;
  conflict_diagnosis: ConflictDiagnosis | null;
}

export interface MenuCostProfile {
  source: string;
  objective_mode: CanteenObjectiveMode | "rule";
  total_cost_cents: number;
  total_budget_cents: number;
  budget_utilization: number;
  per_diner_day_cost_cents: number;
  nutrition_checks: number;
  nutrition_passed: number;
  nutrition_pass_rate: number;
  verified: boolean;
  violation_count: number;
  cost_checks: number;
  capacity_checks: number;
  entries: number;
  unique_dishes: number;
}

export interface FairnessView {
  same_fixture_catalog: boolean;
  same_parameter_snapshot: boolean;
  same_meal_rules: boolean;
  same_nutrition_standards: boolean;
  same_budget_limits: boolean;
  same_capacity_labor_limits: boolean;
  same_repetition_cuisine_rules: boolean;
  same_diner_count_days: boolean;
  both_independently_verified: boolean;
  nutrition_equivalent: boolean;
}

export interface PriceSensitivityRow {
  scenario: string;
  description: string;
  scope: string;
  factor: number;
  candidate_cost_cents: number;
  baseline_cost_cents: number;
  delta_cents: number;
  savings_pct: number;
  candidate_nutrition_pass_rate: number;
  baseline_nutrition_pass_rate: number;
  nutrition_unchanged: boolean;
}

export interface CanteenBaselineComparison {
  report_id: string | null;
  canteen_id: string;
  data_version: string;
  synthetic: boolean;
  baseline_method: string;
  baseline_description: string;
  candidate: MenuCostProfile;
  baseline: MenuCostProfile;
  delta_cents: number;
  savings_pct: number;
  fairness: FairnessView;
  sensitivity: PriceSensitivityRow[];
  sensitivity_min_savings_pct: number;
  sensitivity_max_savings_pct: number;
  caveats: string[];
}

export type FeedbackSignal = "like" | "dislike" | "too_troublesome";

export interface FeedbackEvent {
  id: string;
  household_id: string;
  recipe_id: string;
  signal: FeedbackSignal;
  weight: number;
  created_at: string;
}

export interface PreferenceProfile {
  household_id: string;
  schema_version: string;
  revision: number;
  recipe_weights: Record<string, number>;
  signal_counts: Record<FeedbackSignal, number>;
  total_events: number;
  source: "explicit_feedback";
  sensitive_inference: false;
  signal_weights: Record<FeedbackSignal, number>;
  updated_at: string | null;
}

export interface FeedbackResponse {
  event: FeedbackEvent;
  profile: PreferenceProfile;
}

export type ShareStatus = "active" | "expired" | "revoked";

export interface ShareLinkSummary {
  id: string;
  plan_id: string;
  status: ShareStatus;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
}

export interface ShareLinkCreated {
  link: ShareLinkSummary;
  token: string;
  public_path: string;
}

export interface SharedPlanItem {
  meal: MealType;
  slot: SlotType;
  recipe_name: string;
  servings: number;
  cost_cny: number;
}

export interface SharedPlanDay {
  day: number;
  items: SharedPlanItem[];
}

export interface SharedGroceryItem {
  name: string;
  category: string;
  purchase_g: number;
  pack_count: number;
  pack_size_g: number;
  cost_cny: number;
}

export interface SharedPlanView {
  schema_version: string;
  plan_version: number;
  currency: string;
  total_cost_cny: number;
  days: SharedPlanDay[];
  grocery: SharedGroceryItem[];
  expires_at: string;
}
