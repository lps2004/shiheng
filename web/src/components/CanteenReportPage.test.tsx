import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CanteenReportPage from "./CanteenReportPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const canteen = {
  id: "canteen-800",
  name: "食堂 800 人",
  diner_count: 800,
  days: 28,
  meals: ["breakfast", "lunch", "dinner"],
  budget_per_meal_cny: { breakfast: 5, lunch: 7, dinner: 5.5 },
  total_budget_cny: 380000,
  max_dish_per_week: 3,
  max_cuisine_streak_days: 3,
  synthetic: true,
  data_version: "canteen-fixture-2026.12",
  meal_rules: {},
  capacity: [],
  dish_count: 60,
  standards_count: 27,
};

const okReport = {
  id: "creport-1",
  canteen_id: "canteen-800",
  canteen_name: "食堂 800 人",
  status: "ok",
  created_at: "2026-12-16T00:00:00Z",
  report_version: "1.0",
  data_version: "canteen-fixture-2026.12",
  synthetic: true,
  solver_status: "FEASIBLE",
  solve_ms: 817,
  objective_millicents: 0,
  summary: {
    days: 28,
    diner_count: 800,
    entries: 300,
    unique_dishes: 45,
    total_cost_cents: 35173546,
    total_budget_cents: 38000000,
    budget_utilization: 0.9256,
    per_diner_day_cost_cents: 1570,
    nutrition_checks: 756,
    nutrition_passed: 756,
    nutrition_pass_rate: 1.0,
    capacity_checks: 84,
    packaging_items: 19,
    packaging_packs: 66000,
    packaging_cost_cents: 1234500,
    waste_g: 12345,
    waste_rate: 0.0123,
  },
  menu: [
    {
      day: 1,
      day_cost_cents: 1250000,
      cost_cents: 1250000,
      meals: [
        {
          meal: "breakfast",
          cost_cents_per_serving: 480,
          nutrition_per_serving: {},
          dishes: [
            {
              dish_id: "d1",
              name: "番茄炒蛋",
              slot: "main",
              cuisine: "chinese",
              servings: 800,
              cost_cents_per_serving: 240,
              allergens: [],
            },
          ],
        },
      ],
    },
  ],
  nutrition_checks: [],
  capacity: [],
  packaging: [],
  violations: [],
  consistency_checks: [{ name: "cost", passed: true, detail: "ok" }],
  consistent: true,
  conflict_diagnosis: null,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CanteenReportPage", () => {
  it("starts a task, polls to success and shows the read-only report", async () => {
    let reportCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/canteens/canteen-800") && (!init?.method || init.method === "GET")) {
        return jsonResponse(canteen);
      }
      if (url.endsWith("/canteens/canteen-800/reports") && init?.method === "POST") {
        return jsonResponse(
          {
            id: "ctask-1",
            canteen_id: "canteen-800",
            status: "queued",
            created_at: "2026-12-16T00:00:00Z",
            started_at: null,
            finished_at: null,
            report_id: null,
            error: null,
          },
          202,
        );
      }
      if (url.includes("/canteens/canteen-800/reports")) {
        reportCalls += 1;
        return jsonResponse(
          reportCalls === 1
            ? []
            : [
                {
                  id: "creport-1",
                  canteen_id: "canteen-800",
                  status: "ok",
                  created_at: "2026-12-16T00:00:00Z",
                  total_cost_cents: 35173546,
                  total_budget_cents: 38000000,
                  budget_utilization: 0.9256,
                  nutrition_pass_rate: 1.0,
                },
              ],
        );
      }
      if (url.endsWith("/canteen-tasks/ctask-1")) {
        return jsonResponse({
          id: "ctask-1",
          canteen_id: "canteen-800",
          status: "succeeded",
          created_at: "2026-12-16T00:00:00Z",
          started_at: "2026-12-16T00:00:00Z",
          finished_at: "2026-12-16T00:00:01Z",
          report_id: "creport-1",
          error: null,
        });
      }
      if (url.endsWith("/canteen-reports/creport-1")) {
        return jsonResponse(okReport);
      }
      throw new Error(`unexpected url ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <CanteenReportPage />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByText("食堂 800 人 · 800 人 × 28 天")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "生成 28 天报告" }));

    await waitFor(() => expect(screen.getByText("756/756")).toBeInTheDocument());
    expect(screen.getByText("28 天成本")).toBeInTheDocument();
    expect(screen.getByText("第 1 天")).toBeInTheDocument();
    expect(screen.getByText("番茄炒蛋")).toBeInTheDocument();
  });
});