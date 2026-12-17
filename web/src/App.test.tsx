import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { SharedPlanView } from "./types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const sharedPlan: SharedPlanView = {
  schema_version: "p1-share-v1",
  plan_version: 2,
  currency: "CNY",
  total_cost_cny: 12,
  days: [
    {
      day: 1,
      items: [
        {
          meal: "dinner",
          slot: "main",
          recipe_name: "清蒸鲈鱼",
          servings: 2,
          cost_cny: 12,
        },
      ],
    },
  ],
  grocery: [],
  expires_at: "2026-12-24T08:00:00Z",
};

afterEach(() => {
  window.history.pushState({}, "", "/");
  vi.restoreAllMocks();
});

describe("App public share route", () => {
  it("routes /shared/plans/:token to the standalone read-only page without loading family data", async () => {
    window.history.pushState({}, "", "/shared/plans/app-token-1");
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/shared/plans/app-token-1")) {
        return jsonResponse(sharedPlan);
      }
      throw new Error(`unexpected url ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("清蒸鲈鱼")).toBeInTheDocument();
    expect(screen.getByText("只读共享计划")).toBeInTheDocument();
    expect(screen.queryByText("当前计划")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain(
      "/api/v1/shared/plans/app-token-1",
    );
  });
});