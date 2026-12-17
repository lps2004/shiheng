import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SharedPlanPage from "./SharedPlanPage";
import type { SharedPlanView } from "../types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const sharedPlan: SharedPlanView = {
  schema_version: "p1-share-v1",
  plan_version: 3,
  currency: "CNY",
  total_cost_cny: 25.5,
  days: [
    {
      day: 1,
      items: [
        {
          meal: "breakfast",
          slot: "main",
          recipe_name: "小米粥",
          servings: 2,
          cost_cny: 4.5,
        },
        {
          meal: "lunch",
          slot: "main",
          recipe_name: "番茄炒蛋",
          servings: 2,
          cost_cny: 8,
        },
      ],
    },
  ],
  grocery: [
    {
      name: "番茄",
      category: "蔬菜",
      purchase_g: 500,
      pack_count: 1,
      pack_size_g: 500,
      cost_cny: 6.5,
    },
  ],
  expires_at: "2026-12-24T08:00:00Z",
};

function renderPage(token = "share-token-123") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <SharedPlanPage token={token} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SharedPlanPage", () => {
  it("renders the whitelisted read-only plan and downloads its PDF", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/shared/plans/share-token-123")) {
        return jsonResponse(sharedPlan);
      }
      if (url.endsWith("/api/v1/shared/plans/share-token-123/export.pdf")) {
        return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
          status: 200,
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="shared-plan.pdf"',
          },
        });
      }
      throw new Error(`unexpected url ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn((_blob: Blob) => "blob:mock-shared-pdf");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    let downloadedFilename = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
      function (this: HTMLAnchorElement) {
        downloadedFilename = this.download;
      },
    );

    renderPage();

    expect(await screen.findByText("番茄炒蛋")).toBeInTheDocument();
    expect(screen.getByText("小米粥")).toBeInTheDocument();
    expect(screen.getByText("版本 v3")).toBeInTheDocument();
    expect(screen.getByText("总成本 ¥25.50")).toBeInTheDocument();
    expect(screen.getByText("番茄")).toBeInTheDocument();
    expect(screen.getByText("蔬菜 · 1 × 500g · 采购 500 g")).toBeInTheDocument();
    expect(screen.getByText(/有效期至/)).toBeInTheDocument();
    expect(document.title).toBe("食衡 · 只读共享计划");
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/households")),
    ).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "下载 PDF" }));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
    expect(downloadedFilename).toBe("shared-plan.pdf");
    expect(
      await screen.findByText("只读计划 PDF 已开始下载。"),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/shared/plans/share-token-123/export.pdf",
      expect.objectContaining({ headers: { Accept: "application/pdf" } }),
    );
  });

  it("shows a uniform unavailable state for an invalid or revoked token and supports retry", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ error: { message: "share link unavailable" } }, 404),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage("bad-token");

    expect(
      await screen.findByRole("heading", { name: "分享链接不可用或已失效" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/share link unavailable/)).not.toBeInTheDocument();
    expect(screen.getByText(/请联系分享者重新生成只读链接/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });
});