import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CanteenReportPage from "./CanteenReportPage";
import type {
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
});