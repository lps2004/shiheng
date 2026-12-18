import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CanteenReportPage from "./CanteenReportPage";
import type {
  CanteenBaselineComparison,
  CanteenReport,
  CanteenReportSummary,
  CanteenTaskView,
} from "../types";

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
  region: "CN",
  region_label: "全国基准（合成）",
  currency: "CNY",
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

const okReport: CanteenReport = {
  id: "creport-1",
  canteen_id: "canteen-800",
  canteen_name: "食堂 800 人",
  status: "ok",
  created_at: "2026-12-16T00:00:00Z",
  report_version: "1.0",
  version: 1,
  objective_mode: "feasible",
  parent_report_id: null,
  published_at: null,
  locked: false,
  publication_note: null,
  adjustments: [],
  parameters: {
    total_budget_cny: "380000",
    budget_per_meal_cny: { breakfast: "5", lunch: "7", dinner: "5.5" },
    standards: [],
    capacities: [
      {
        meal_type: "breakfast",
        max_servings_per_hour: 1000,
        available_hours: 2,
        labor_count: 4,
      },
      {
        meal_type: "lunch",
        max_servings_per_hour: 1200,
        available_hours: 8,
        labor_count: 6,
      },
      {
        meal_type: "dinner",
        max_servings_per_hour: 1000,
        available_hours: 2,
        labor_count: 4,
      },
    ],
  },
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

function makeReport(
  overrides: Partial<CanteenReport> & { id: string },
): CanteenReport {
  return { ...okReport, ...overrides };
}

function makeSummary(report: CanteenReport): CanteenReportSummary {
  return {
    id: report.id,
    canteen_id: report.canteen_id,
    status: report.status,
    created_at: report.created_at,
    version: report.version,
    parent_report_id: report.parent_report_id,
    published_at: report.published_at,
    locked: report.locked,
    publication_note: report.publication_note,
    total_cost_cents: report.summary?.total_cost_cents ?? null,
    total_budget_cents: report.summary?.total_budget_cents ?? null,
    budget_utilization: report.summary?.budget_utilization ?? null,
    nutrition_pass_rate: report.summary?.nutrition_pass_rate ?? null,
  };
}

function makeTask(overrides: Partial<CanteenTaskView> & { id: string }): CanteenTaskView {
  return {
    canteen_id: "canteen-800",
    status: "queued",
    created_at: "2026-12-16T00:00:00Z",
    started_at: null,
    finished_at: null,
    report_id: null,
    error: null,
    ...overrides,
  };
}

const costComparison: CanteenBaselineComparison = {
  report_id: "creport-cost",
  canteen_id: "canteen-800",
  data_version: "canteen-fixture-2026.12",
  synthetic: true,
  baseline_method: "rule-cyclic-7day-v1",
  baseline_description:
    "Deterministic 7-day cyclic rule menu: minimum-dish nutrition-feasible meal combinations rotated by a fixed stride, repeated across the canteen cycle; no CP-SAT and no cost objective.",
  candidate: {
    source: "candidate",
    objective_mode: "cost",
    total_cost_cents: 32058736,
    total_budget_cents: 38000000,
    budget_utilization: 0.8437,
    per_diner_day_cost_cents: 1431,
    nutrition_checks: 756,
    nutrition_passed: 756,
    nutrition_pass_rate: 1,
    verified: true,
    violation_count: 0,
    cost_checks: 84,
    capacity_checks: 84,
    entries: 280,
    unique_dishes: 32,
  },
  baseline: {
    source: "rule_baseline",
    objective_mode: "rule",
    total_cost_cents: 35926272,
    total_budget_cents: 38000000,
    budget_utilization: 0.9454,
    per_diner_day_cost_cents: 1604,
    nutrition_checks: 756,
    nutrition_passed: 756,
    nutrition_pass_rate: 1,
    verified: true,
    violation_count: 0,
    cost_checks: 84,
    capacity_checks: 84,
    entries: 280,
    unique_dishes: 32,
  },
  delta_cents: 3867536,
  savings_pct: 10.7652,
  fairness: {
    same_fixture_catalog: true,
    same_parameter_snapshot: true,
    same_meal_rules: true,
    same_nutrition_standards: true,
    same_budget_limits: true,
    same_capacity_labor_limits: true,
    same_repetition_cuisine_rules: true,
    same_diner_count_days: true,
    both_independently_verified: true,
    nutrition_equivalent: true,
  },
  sensitivity: [
    {
      scenario: "all_plus_5pct",
      description: "All ingredient prices +5%",
      scope: "all",
      factor: 1.05,
      candidate_cost_cents: 33661673,
      baseline_cost_cents: 37722586,
      delta_cents: 4060913,
      savings_pct: 10.7652,
      candidate_nutrition_pass_rate: 1,
      baseline_nutrition_pass_rate: 1,
      nutrition_unchanged: true,
    },
    {
      scenario: "all_minus_5pct",
      description: "All ingredient prices -5%",
      scope: "all",
      factor: 0.95,
      candidate_cost_cents: 30455800,
      baseline_cost_cents: 34129958,
      delta_cents: 3674158,
      savings_pct: 10.7652,
      candidate_nutrition_pass_rate: 1,
      baseline_nutrition_pass_rate: 1,
      nutrition_unchanged: true,
    },
    {
      scenario: "protein_plus_10pct",
      description: "Protein ingredient prices +10%",
      scope: "protein",
      factor: 1.1,
      candidate_cost_cents: 33400000,
      baseline_cost_cents: 37000000,
      delta_cents: 3600000,
      savings_pct: 9.7297,
      candidate_nutrition_pass_rate: 1,
      baseline_nutrition_pass_rate: 1,
      nutrition_unchanged: true,
    },
    {
      scenario: "vegetable_plus_10pct",
      description: "Vegetable ingredient prices +10%",
      scope: "vegetable",
      factor: 1.1,
      candidate_cost_cents: 32200000,
      baseline_cost_cents: 36000000,
      delta_cents: 3800000,
      savings_pct: 10.5556,
      candidate_nutrition_pass_rate: 1,
      baseline_nutrition_pass_rate: 1,
      nutrition_unchanged: true,
    },
    {
      scenario: "grain_plus_10pct",
      description: "Grain ingredient prices +10%",
      scope: "grain",
      factor: 1.1,
      candidate_cost_cents: 32058736,
      baseline_cost_cents: 35926272,
      delta_cents: 3867536,
      savings_pct: 10.7652,
      candidate_nutrition_pass_rate: 1,
      baseline_nutrition_pass_rate: 1,
      nutrition_unchanged: true,
    },
  ],
  sensitivity_min_savings_pct: 9.7297,
  sensitivity_max_savings_pct: 10.7652,
  caveats: [
    "Synthetic fixture comparison: deterministic rule baseline, not a real canteen menu.",
    "Nutrition equivalence means both menus pass the same nutrient windows.",
    "Costs exclude packaging purchase rounding differences.",
    "Sensitivity rows re-price fixed menus only.",
    "Cost objective is time-limited and not a proof of global optimality.",
  ],
};

function makeComparison(
  overrides: Partial<CanteenBaselineComparison> = {},
): CanteenBaselineComparison {
  return {
    ...costComparison,
    ...overrides,
    candidate: { ...costComparison.candidate, ...(overrides.candidate ?? {}) },
    baseline: { ...costComparison.baseline, ...(overrides.baseline ?? {}) },
    fairness: { ...costComparison.fairness, ...(overrides.fairness ?? {}) },
    sensitivity: overrides.sensitivity ?? costComparison.sensitivity,
  };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <CanteenReportPage />
    </QueryClientProvider>,
  );
}

function baseFetch(url: string, init?: RequestInit): Response | null {
  if (
    url.endsWith("/canteens") &&
    (!init?.method || init.method === "GET")
  ) {
    return jsonResponse([canteen]);
  }
  if (
    url.endsWith("/canteens/canteen-800") &&
    (!init?.method || init.method === "GET")
  ) {
    return jsonResponse(canteen);
  }
  return null;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("CanteenReportPage", () => {
  it("starts a task, polls to success and shows the report with release controls", async () => {
    let reportCalls = 0;
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          init?.method === "POST"
        ) {
          return jsonResponse(makeTask({ id: "ctask-1" }), 202);
        }
        if (url.includes("/canteens/canteen-800/reports")) {
          reportCalls += 1;
          return jsonResponse(
            reportCalls === 1 ? [] : [makeSummary(okReport)],
          );
        }
        if (url.endsWith("/canteen-tasks/ctask-1")) {
          return jsonResponse(
            makeTask({
              id: "ctask-1",
              status: "succeeded",
              started_at: "2026-12-16T00:00:00Z",
              finished_at: "2026-12-16T00:00:01Z",
              report_id: "creport-1",
            }),
          );
        }
        if (url.endsWith("/canteen-reports/creport-1")) {
          return jsonResponse(okReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText("食堂 800 人 · 800 人 × 28 天"),
      ).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "生成 28 天报告" }));

    await waitFor(() =>
      expect(screen.getByText("756/756")).toBeInTheDocument(),
    );
    expect(screen.getByText("28 天成本")).toBeInTheDocument();
    expect(screen.getByText("第 1 天")).toBeInTheDocument();
    expect(screen.getByText("番茄炒蛋")).toBeInTheDocument();
    expect(screen.getByText(/修订 v1/)).toHaveTextContent("无调整");
    expect(screen.getAllByText("草稿").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "下载 PDF" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "发布并锁定" })).toBeEnabled();
  });

  it("downloads the PDF and publishes with a trimmed note, then locks the report", async () => {
    let lockedReport = okReport;
    let publishCalls = 0;
    const publishBodies: unknown[] = [];
    let pdfCalls = 0;
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          init?.method !== "POST"
        ) {
          return jsonResponse([makeSummary(lockedReport)]);
        }
        if (url.endsWith("/canteen-reports/creport-1/export.pdf")) {
          pdfCalls += 1;
          expect(
            (init?.headers as Record<string, string> | undefined)?.Accept,
          ).toBe("application/pdf");
          return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
            status: 200,
            headers: {
              "Content-Type": "application/pdf",
              "Content-Disposition":
                'attachment; filename="shiheng-canteen-report-creport-1.pdf"',
            },
          });
        }
        if (url.endsWith("/canteen-reports/creport-1/publish")) {
          publishCalls += 1;
          expect(init?.method).toBe("POST");
          const body = JSON.parse(String(init?.body ?? "{}"));
          publishBodies.push(body);
          lockedReport = makeReport({
            id: "creport-1",
            locked: true,
            published_at: "2026-12-16T08:30:00Z",
            publication_note: body.note ?? null,
          });
          return jsonResponse(lockedReport);
        }
        if (url.endsWith("/canteen-reports/creport-1")) {
          return jsonResponse(okReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn((_blob: Blob) => "blob:mock-pdf");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    let downloadedFilename = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
      function (this: HTMLAnchorElement) {
        downloadedFilename = this.download;
      },
    );
    renderPage();

    const historyButton = await screen.findByRole("button", {
      name: /creport-1 · 通过 · v1/,
    });
    fireEvent.click(historyButton);
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-1" }),
      ).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "下载 PDF" }));
    await waitFor(() => expect(pdfCalls).toBe(1));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
    const downloadedBlob = createObjectURL.mock.calls[0][0];
    expect(downloadedBlob.size).toBe(13);
    expect(downloadedBlob.type).toBe("application/pdf");
    expect(downloadedFilename).toBe("shiheng-canteen-report-creport-1.pdf");
    await waitFor(() => expect(revokeObjectURL).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: "发布并锁定" }));
    const noteInput = screen.getByLabelText("发布备注（可选）");
    fireEvent.change(noteInput, {
      target: { value: "  复核<通过> & 归档  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "确认发布并锁定" }));

    await waitFor(() => expect(publishCalls).toBe(1));
    expect(publishBodies).toEqual([{ note: "复核<通过> & 归档" }]);
    await waitFor(() =>
      expect(
        screen.getByText(/备注：复核<通过> & 归档/),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByRole("status"),
    ).toHaveTextContent("已发布并锁定；后续修改请先克隆为新版本。");
    expect(
      screen.queryByRole("button", { name: "调整并重算" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "发布并锁定" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "克隆为新版本" }),
    ).toBeEnabled();
    expect(
      screen.getByText("已锁定：如需调整，请先克隆为新版本"),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /creport-1 · 通过 · v1/ }))
        .toHaveTextContent("已发布"),
    );
  });

  it("clones a locked report, validates inputs, recalculates and follows the new version", async () => {
    const lockedV2 = makeReport({
      id: "creport-2",
      version: 2,
      locked: true,
      published_at: "2026-12-16T09:00:00Z",
      publication_note: "复核通过",
    });
    const clonedV3 = makeReport({
      id: "creport-3",
      version: 3,
      parent_report_id: "creport-2",
    });
    const recalcV4 = makeReport({
      id: "creport-4",
      version: 4,
      parent_report_id: "creport-3",
      adjustments: [
        { kind: "budget", summary: "总预算 380000 -> 360000" },
        { kind: "lunch_hours", summary: "午餐工时 8 -> 9" },
      ],
      parameters: {
        ...okReport.parameters!,
        total_budget_cny: "360000",
        capacities: okReport.parameters!.capacities.map((item) =>
          item.meal_type === "lunch"
            ? { ...item, available_hours: 9 }
            : item,
        ),
      },
    });
    const reports: Record<string, CanteenReport> = {
      "creport-2": lockedV2,
      "creport-3": clonedV3,
      "creport-4": recalcV4,
    };
    let historySummaries = [makeSummary(lockedV2)];
    const recalcBodies: unknown[] = [];
    let cloneCalls = 0;
    let taskCalls = 0;
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          init?.method !== "POST"
        ) {
          return jsonResponse(historySummaries);
        }
        if (
          url.endsWith("/canteen-reports/creport-2/clone") &&
          init?.method === "POST"
        ) {
          cloneCalls += 1;
          historySummaries = [makeSummary(clonedV3), ...historySummaries];
          return jsonResponse(clonedV3, 201);
        }
        if (
          url.endsWith("/canteen-reports/creport-3/recalculate") &&
          init?.method === "POST"
        ) {
          recalcBodies.push(JSON.parse(String(init?.body ?? "{}")));
          historySummaries = [makeSummary(recalcV4), ...historySummaries];
          return jsonResponse(
            makeTask({
              id: "ctask-2",
              kind: "recalculate",
              source_report_id: "creport-3",
            }),
            202,
          );
        }
        if (url.endsWith("/canteen-tasks/ctask-2")) {
          taskCalls += 1;
          return jsonResponse(
            makeTask({
              id: "ctask-2",
              kind: "recalculate",
              source_report_id: "creport-3",
              status: "succeeded",
              report_id: "creport-4",
            }),
          );
        }
        const reportMatch = /\/canteen-reports\/([^/]+)$/.exec(url);
        if (reportMatch && (!init?.method || init.method === "GET")) {
          const found = reports[reportMatch[1]];
          if (found) return jsonResponse(found);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-2 · 通过 · v2/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-2" }),
      ).toBeInTheDocument(),
    );
    expect(screen.getAllByText(/已发布并锁定/).length).toBeGreaterThan(0);
    expect(
      screen.queryByRole("button", { name: "调整并重算" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "发布并锁定" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "克隆为新版本" }));
    await waitFor(() => expect(cloneCalls).toBe(1));
    await waitFor(() =>
      expect(screen.getByText(/修订 v3/)).toBeInTheDocument(),
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "已克隆为 v3（未锁定）；可继续调整重算或发布。",
    );
    expect(
      screen.getByRole("button", { name: "creport-2" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("草稿").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "调整并重算" }));
    fireEvent.click(screen.getByRole("button", { name: "开始重算" }));
    expect(
      await screen.findByText("请至少填写一项调整（总预算或午餐可用工时）。"),
    ).toBeInTheDocument();
    expect(recalcBodies).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/总预算（元）/), {
      target: { value: "12.345" },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始重算" }));
    expect(
      await screen.findByText("总预算需为大于 0 的金额（最多两位小数）。"),
    ).toBeInTheDocument();
    expect(recalcBodies).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/总预算（元）/), {
      target: { value: "360000" },
    });
    fireEvent.change(screen.getByLabelText(/午餐可用工时（小时）/), {
      target: { value: "9" },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始重算" }));

    await waitFor(() => expect(recalcBodies).toEqual([
      {
        budget: { total_budget_cny: "360000" },
        capacities: [{ meal_type: "lunch", available_hours: 9 }],
      },
    ]));
    await waitFor(
      () =>
        expect(screen.getByText(/修订 v4/)).toBeInTheDocument(),
      { timeout: 3000 },
    );
    expect(screen.getByText(/修订 v4/)).toHaveTextContent("调整 2 项");
    expect(screen.getByRole("status")).toHaveTextContent(
      "重算完成，已切换到新版本。",
    );
    expect(screen.getByText(/任务 ctask-2 · 已完成 · 来源 creport-3/)).toBeInTheDocument();
    expect(taskCalls).toBeGreaterThan(0);
  });

  it("does not hijack the selected report when an earlier recalculation finishes", async () => {
    const reportA = makeReport({ id: "creport-a" });
    const reportB = makeReport({ id: "creport-b" });
    const reportA2 = makeReport({
      id: "creport-a2",
      version: 2,
      parent_report_id: "creport-a",
    });
    const reports: Record<string, CanteenReport> = {
      "creport-a": reportA,
      "creport-b": reportB,
    };
    let finishTask = false;
    let historyCalls = 0;
    let recalcCalls = 0;
    let taskCalls = 0;
    let fetchedA2 = false;
    const historySummaries = [makeSummary(reportA), makeSummary(reportB)];
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          init?.method !== "POST"
        ) {
          historyCalls += 1;
          return jsonResponse(
            finishTask
              ? [makeSummary(reportA2), ...historySummaries]
              : historySummaries,
          );
        }
        if (
          url.endsWith("/canteen-reports/creport-a/recalculate") &&
          init?.method === "POST"
        ) {
          recalcCalls += 1;
          return jsonResponse(
            makeTask({
              id: "ctask-9",
              kind: "recalculate",
              source_report_id: "creport-a",
            }),
            202,
          );
        }
        if (url.endsWith("/canteen-tasks/ctask-9")) {
          taskCalls += 1;
          return jsonResponse(
            makeTask({
              id: "ctask-9",
              kind: "recalculate",
              source_report_id: "creport-a",
              status: finishTask ? "succeeded" : "running",
              report_id: finishTask ? "creport-a2" : null,
            }),
          );
        }
        if (url.endsWith("/canteen-reports/creport-a2")) {
          fetchedA2 = true;
          reports["creport-a2"] = reportA2;
          return jsonResponse(reportA2);
        }
        const reportMatch = /\/canteen-reports\/([^/]+)$/.exec(url);
        if (reportMatch && (!init?.method || init.method === "GET")) {
          const found = reports[reportMatch[1]];
          if (found) return jsonResponse(found);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-a · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-a" }),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "调整并重算" }));
    fireEvent.change(screen.getByLabelText(/总预算（元）/), {
      target: { value: "360000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始重算" }));
    await waitFor(() => expect(recalcCalls).toBe(1));
    await waitFor(() => expect(taskCalls).toBeGreaterThan(0));
    expect(
      screen.getByRole("button", { name: "克隆为新版本" }),
    ).toBeDisabled();

    fireEvent.click(
      screen.getByRole("button", { name: /creport-b · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-b" }),
      ).toBeInTheDocument(),
    );

    finishTask = true;
    await waitFor(() => expect(historyCalls).toBeGreaterThanOrEqual(2), {
      timeout: 4000,
    });
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "克隆为新版本" }),
      ).toBeEnabled(),
    );
    expect(
      screen.getByRole("heading", { name: "creport-b" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/修订 v2/)).not.toBeInTheDocument();
    expect(screen.queryByText("重算完成，已切换到新版本。")).not.toBeInTheDocument();
    expect(fetchedA2).toBe(false);
    expect(
      screen.getByRole("button", { name: /creport-a2 · 通过 · v2/ }),
    ).toBeInTheDocument();
  });

  it("shows a publish error, keeps the note for retry, and locks after retry succeeds", async () => {
    let failPublish = true;
    let lockedReport = okReport;
    const publishBodies: unknown[] = [];
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          init?.method !== "POST"
        ) {
          return jsonResponse([makeSummary(lockedReport)]);
        }
        if (url.endsWith("/canteen-reports/creport-1/publish")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          publishBodies.push(body);
          if (failPublish) {
            return jsonResponse(
              {
                error: {
                  code: "VALIDATION_ERROR",
                  message: "报告已锁定，不能重复发布",
                },
              },
              422,
            );
          }
          lockedReport = makeReport({
            id: "creport-1",
            locked: true,
            published_at: "2026-12-16T10:00:00Z",
            publication_note: body.note ?? null,
          });
          return jsonResponse(lockedReport);
        }
        if (url.endsWith("/canteen-reports/creport-1")) {
          return jsonResponse(okReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-1 · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-1" }),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "发布并锁定" }));
    const noteInput = screen.getByLabelText("发布备注（可选）");
    fireEvent.change(noteInput, { target: { value: " 归档 12 月 " } });
    fireEvent.click(screen.getByRole("button", { name: "确认发布并锁定" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "报告已锁定，不能重复发布",
    );
    expect(screen.getByLabelText("发布备注（可选）")).toHaveValue(" 归档 12 月 ");
    expect(
      screen.getByRole("button", { name: "确认发布并锁定" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "调整并重算" }),
    ).toBeInTheDocument();

    failPublish = false;
    fireEvent.click(screen.getByRole("button", { name: "确认发布并锁定" }));
    await waitFor(() =>
      expect(screen.getByText(/备注：归档 12 月/)).toBeInTheDocument(),
    );
    expect(publishBodies).toEqual([
      { note: "归档 12 月" },
      { note: "归档 12 月" },
    ]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "发布并锁定" }),
    ).not.toBeInTheDocument();
  });

  it("generates a cost-objective report and renders the baseline comparison panel", async () => {
    const costReport = makeReport({
      id: "creport-cost",
      objective_mode: "cost",
      summary: {
        ...okReport.summary!,
        total_cost_cents: 32058736,
        budget_utilization: 0.8437,
        per_diner_day_cost_cents: 1431,
      },
    });
    let started = false;
    let historyCalls = 0;
    let comparisonCalls = 0;
    const startRequests: { url: string; method: string | undefined }[] = [];
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.includes("/canteens/canteen-800/reports") &&
          init?.method === "POST"
        ) {
          startRequests.push({ url, method: init.method });
          started = true;
          return jsonResponse(makeTask({ id: "ctask-cost" }), 202);
        }
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          !init?.method
        ) {
          historyCalls += 1;
          return jsonResponse(started ? [makeSummary(costReport)] : []);
        }
        if (url.endsWith("/canteen-tasks/ctask-cost")) {
          return jsonResponse(
            makeTask({
              id: "ctask-cost",
              status: "succeeded",
              report_id: "creport-cost",
            }),
          );
        }
        if (url.endsWith("/canteen-reports/creport-cost/baseline-comparison")) {
          comparisonCalls += 1;
          expect(init?.method ?? "GET").toBe("GET");
          return jsonResponse(makeComparison({ report_id: "creport-cost" }));
        }
        if (url.endsWith("/canteen-reports/creport-cost")) {
          return jsonResponse(costReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText("食堂 800 人 · 800 人 × 28 天"),
      ).toBeInTheDocument(),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "生成成本目标报告" }),
    );

    await waitFor(() =>
      expect(
        screen.getByText("成本目标报告生成完成，已载入新报告。"),
      ).toBeInTheDocument(),
    );
    expect(startRequests).toEqual([
      {
        url: expect.stringContaining(
          "/canteens/canteen-800/reports?objective=cost",
        ),
        method: "POST",
      },
    ]);
    expect(
      screen.getByRole("heading", { name: "creport-cost" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/生成目标：/)).toHaveTextContent("成本最小化");
    expect(screen.getByText("成本目标")).toBeInTheDocument();
    expect(comparisonCalls).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: "基线对比" }));
    const region = await screen.findByRole("region", {
      name: "规则基线对比",
    });
    expect(comparisonCalls).toBe(1);
    expect(
      within(region).getByText(/基线方法：rule-cyclic-7day-v1/),
    ).toBeInTheDocument();
    expect(within(region).getByText("10/10 通过")).toBeInTheDocument();
    expect(
      within(region).getAllByText("+¥38675.36").length,
    ).toBeGreaterThan(0);
    expect(
      within(region).getAllByText("¥320587.36").length,
    ).toBeGreaterThan(0);
    expect(
      within(region).getAllByText("¥359262.72").length,
    ).toBeGreaterThan(0);
    expect(within(region).getAllByText("+10.77%").length).toBeGreaterThan(0);
    expect(
      within(region).getAllByText(/\+9\.73%/).length,
    ).toBeGreaterThan(0);
    expect(
      within(region).getByText("价格敏感性（固定菜单重算，不重新求解）"),
    ).toBeInTheDocument();
    const table = within(region).getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(6);
    expect(within(table).getByText("全部食材 +5%")).toBeInTheDocument();
    expect(within(table).getByText("谷物类 +10%")).toBeInTheDocument();
    expect(
      within(region).getByText(/候选报告使用 CP-SAT 成本目标/),
    ).toBeInTheDocument();
    expect(
      within(region).getByText("接口原始口径（5 条）"),
    ).toBeInTheDocument();
    expect(historyCalls).toBeGreaterThanOrEqual(1);
  });

  it("shows the feasible-mode warning and recovers from a comparison error on retry", async () => {
    let comparisonCalls = 0;
    const feasibleComparison = makeComparison({
      report_id: "creport-1",
      candidate: {
        ...costComparison.candidate,
        objective_mode: "feasible",
        total_cost_cents: 35173546,
        budget_utilization: 0.9256,
        per_diner_day_cost_cents: 1570,
      },
      delta_cents: 752726,
      savings_pct: 2.0952,
      sensitivity_min_savings_pct: 1.5,
      sensitivity_max_savings_pct: 2.1,
    });
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          !init?.method
        ) {
          return jsonResponse([makeSummary(okReport)]);
        }
        if (url.endsWith("/canteen-reports/creport-1/baseline-comparison")) {
          comparisonCalls += 1;
          expect(init?.method ?? "GET").toBe("GET");
          if (comparisonCalls === 1) {
            return jsonResponse(
              {
                error: {
                  code: "VALIDATION_ERROR",
                  message: "报告参数与当前 fixture 快照不一致，不能做公平基线对比",
                },
              },
              422,
            );
          }
          return jsonResponse(feasibleComparison);
        }
        if (url.endsWith("/canteen-reports/creport-1")) {
          return jsonResponse(okReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-1 · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-1" }),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "基线对比" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "报告参数与当前 fixture 快照不一致，不能做公平基线对比",
    );
    expect(comparisonCalls).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "重试" }));

    const region = await screen.findByRole("region", {
      name: "规则基线对比",
    });
    expect(comparisonCalls).toBe(2);
    expect(within(region).getByText("候选：可行解")).toBeInTheDocument();
    expect(
      within(region).getByText(
        /候选报告为可行解模式（未启用成本目标）；该差异属偶然，不做降本结论/,
      ),
    ).toBeInTheDocument();
    expect(within(region).getByText("10/10 通过")).toBeInTheDocument();
    expect(within(region).getAllByText(/\+2\.10%/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps comparison results bound to the selected report when an earlier comparison resolves late", async () => {
    const reportA = makeReport({ id: "creport-a", objective_mode: "cost" });
    const reportB = makeReport({ id: "creport-b", objective_mode: "cost" });
    let resolveA: ((response: Response) => void) | null = null;
    const pendingA = new Promise<Response>((resolve) => {
      resolveA = resolve;
    });
    const comparisonB = makeComparison({
      report_id: "creport-b",
      candidate: {
        ...costComparison.candidate,
        total_cost_cents: 10000000,
      },
      baseline: {
        ...costComparison.baseline,
        total_cost_cents: 12000000,
      },
      delta_cents: 2000000,
      savings_pct: 16.6667,
      sensitivity_min_savings_pct: 4.56,
      sensitivity_max_savings_pct: 16.6667,
    });
    const reports: Record<string, CanteenReport> = {
      "creport-a": reportA,
      "creport-b": reportB,
    };
    const comparisonUrls: string[] = [];
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const base = baseFetch(url, init);
        if (base) return base;
        if (
          url.endsWith("/canteens/canteen-800/reports") &&
          !init?.method
        ) {
          return jsonResponse([makeSummary(reportA), makeSummary(reportB)]);
        }
        if (url.endsWith("/canteen-reports/creport-a/baseline-comparison")) {
          comparisonUrls.push(url);
          return pendingA;
        }
        if (url.endsWith("/canteen-reports/creport-b/baseline-comparison")) {
          comparisonUrls.push(url);
          return jsonResponse(comparisonB);
        }
        const reportMatch = /\/canteen-reports\/([^/]+)$/.exec(url);
        if (reportMatch && (!init?.method || init.method === "GET")) {
          const found = reports[reportMatch[1]];
          if (found) return jsonResponse(found);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-a · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-a" }),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "基线对比" }));
    await waitFor(() => expect(resolveA).not.toBeNull());

    fireEvent.click(
      screen.getByRole("button", { name: /creport-b · 通过 · v1/ }),
    );
    const regionB = await screen.findByRole("region", {
      name: "规则基线对比",
    });
    expect(
      await within(regionB).findByText("+¥20000.00"),
    ).toBeInTheDocument();
    expect(
      within(regionB).getAllByText(/\+16\.67%/).length,
    ).toBeGreaterThan(0);

    resolveA!(
      jsonResponse(
        makeComparison({
          report_id: "creport-a",
          delta_cents: 9900000,
          savings_pct: 99.99,
          sensitivity_min_savings_pct: 99.99,
          sensitivity_max_savings_pct: 99.99,
        }),
      ),
    );
    await waitFor(() =>
      expect(screen.queryByText("+¥99000.00")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("heading", { name: "creport-b" }),
    ).toBeInTheDocument();
    expect(screen.getByText("+¥20000.00")).toBeInTheDocument();
    expect(screen.queryByText("+99.99%")).not.toBeInTheDocument();
    expect(comparisonUrls).toEqual([
      expect.stringContaining("/canteen-reports/creport-a/baseline-comparison"),
      expect.stringContaining("/canteen-reports/creport-b/baseline-comparison"),
    ]);
  });

  it("switches canteen profile, clears the old report/task context and starts the next canteen explicitly", async () => {
    const eastCanteen = {
      ...canteen,
      id: "canteen-500-east",
      name: "食堂 500 人（华东）",
      diner_count: 500,
      region: "CN-SH",
      region_label: "华东示例区（合成）",
    };
    const eastReport = makeReport({
      id: "creport-east",
      canteen_id: "canteen-500-east",
      canteen_name: "食堂 500 人（华东）",
      summary: { ...okReport.summary!, diner_count: 500 },
    });
    let resolveOldTask: ((response: Response) => void) | null = null;
    const pendingOldTask = new Promise<Response>((resolve) => {
      resolveOldTask = resolve;
    });
    const startUrls: string[] = [];
    let eastStarted = false;

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/canteens") && (!init?.method || init.method === "GET")) {
          return jsonResponse([canteen, eastCanteen]);
        }
        if (url.endsWith("/canteens/canteen-800") && !init?.method) {
          return jsonResponse(canteen);
        }
        if (url.endsWith("/canteens/canteen-500-east") && !init?.method) {
          return jsonResponse(eastCanteen);
        }
        if (url.endsWith("/canteens/canteen-800/reports") && !init?.method) {
          return jsonResponse([makeSummary(okReport)]);
        }
        if (url.endsWith("/canteens/canteen-500-east/reports") && !init?.method) {
          return jsonResponse(eastStarted ? [makeSummary(eastReport)] : []);
        }
        if (url.endsWith("/canteens/canteen-800/reports") && init?.method === "POST") {
          startUrls.push(url);
          return jsonResponse(makeTask({ id: "ctask-old" }), 202);
        }
        if (url.endsWith("/canteens/canteen-500-east/reports") && init?.method === "POST") {
          startUrls.push(url);
          eastStarted = true;
          return jsonResponse(makeTask({ id: "ctask-new", canteen_id: "canteen-500-east" }), 202);
        }
        if (url.endsWith("/canteen-tasks/ctask-old")) {
          return pendingOldTask;
        }
        if (url.endsWith("/canteen-tasks/ctask-new")) {
          return jsonResponse(
            makeTask({
              id: "ctask-new",
              canteen_id: "canteen-500-east",
              status: "succeeded",
              report_id: "creport-east",
            }),
          );
        }
        if (url.endsWith("/canteen-reports/creport-1")) {
          return jsonResponse(okReport);
        }
        if (url.endsWith("/canteen-reports/creport-east")) {
          return jsonResponse(eastReport);
        }
        throw new Error(`unexpected url ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: /creport-1 · 通过 · v1/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "creport-1" }),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "生成 28 天报告" }));
    await waitFor(() => expect(resolveOldTask).not.toBeNull());

    const select = screen.getByRole("combobox", { name: "选择食堂" }) as HTMLSelectElement;
    expect(select.value).toBe("canteen-800");
    fireEvent.change(select, { target: { value: "canteen-500-east" } });

    await waitFor(() =>
      expect(
        screen.getByText("食堂 500 人（华东） · 500 人 × 28 天"),
      ).toBeInTheDocument(),
    );
    expect(select.value).toBe("canteen-500-east");
    expect(
      screen.getByText("华东示例区（合成） · CN-SH"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "creport-1" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/还没有报告/)).toBeInTheDocument();

    resolveOldTask!(
      jsonResponse(
        makeTask({
          id: "ctask-old",
          canteen_id: "canteen-800",
          status: "succeeded",
          report_id: "creport-1",
        }),
      ),
    );
    await waitFor(() => {
      expect(
        screen.queryByRole("heading", { name: "creport-1" }),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText("生成完成，已载入新报告。"),
      ).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "生成 28 天报告" }));
    await waitFor(() =>
      expect(
        screen.getByText("生成完成，已载入新报告。"),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByRole("heading", { name: "creport-east" }),
    ).toBeInTheDocument();
    expect(startUrls).toEqual([
      expect.stringContaining("/canteens/canteen-800/reports"),
      expect.stringContaining("/canteens/canteen-500-east/reports"),
    ]);
    expect(screen.getByText(/华东示例区（合成） · CN-SH/)).toBeInTheDocument();
  });
});