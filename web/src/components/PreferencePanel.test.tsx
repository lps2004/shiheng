import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PreferencePanel from "./PreferencePanel";
import type {
  FeedbackEvent,
  FeedbackSignal,
  Plan,
  PreferenceProfile,
  Recipe,
} from "../types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const plan: Plan = {
  id: "p1",
  household_id: "h1",
  days: [
    {
      day: 1,
      items: [
        { meal: "breakfast", slot: "main", recipe_id: "r1", servings: 1, cost_cents: 500 },
        { meal: "lunch", slot: "main", recipe_id: "r1", servings: 2, cost_cents: 900 },
      ],
    },
  ],
  status: "optimal",
  total_cost_cents: 1400,
  solve_ms: 42,
  version: 1,
  parent_plan_id: null,
  grocery: null,
  created_at: "2026-12-17T10:00:00Z",
};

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
];

function buildProfile(
  householdId: string,
  events: FeedbackEvent[],
  revision: number,
): PreferenceProfile {
  const ordered = [...events].sort((a, b) =>
    `${a.created_at}-${a.id}`.localeCompare(`${b.created_at}-${b.id}`),
  );
  const latest = new Map<string, FeedbackSignal>();
  const counts: Record<FeedbackSignal, number> = { like: 0, dislike: 0, too_troublesome: 0 };
  for (const event of ordered) {
    latest.set(event.recipe_id, event.signal);
    counts[event.signal] += 1;
  }
  const weights: Record<string, number> = {};
  for (const [recipeId, signal] of latest) {
    weights[recipeId] = signal === "like" ? 1 : signal === "dislike" ? -1 : -0.5;
  }
  return {
    household_id: householdId,
    schema_version: "p1-pref-v1",
    revision,
    recipe_weights: weights,
    signal_counts: counts,
    total_events: events.length,
    source: "explicit_feedback",
    sensitive_inference: false,
    signal_weights: { like: 1, dislike: -1, too_troublesome: -0.5 },
    updated_at: events.length > 0 ? ordered[ordered.length - 1].created_at : null,
  };
}

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <PreferencePanel householdId="h1" recipes={recipes} plan={plan} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("PreferencePanel", () => {
  it("shows the explicit profile and posts recipe feedback with latest-signal state", async () => {
    let events: FeedbackEvent[] = [
      {
        id: "ev-1",
        household_id: "h1",
        recipe_id: "r1",
        signal: "like",
        weight: 1,
        created_at: "2026-12-17T10:00:00Z",
      },
    ];
    let revision = 1;
    const postBodies: unknown[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/households/h1/feedback") && method === "GET") {
        return jsonResponse(events);
      }
      if (url.endsWith("/households/h1/preference-profile") && method === "GET") {
        return jsonResponse(buildProfile("h1", events, revision));
      }
      if (url.endsWith("/households/h1/feedback") && method === "POST") {
        const body = JSON.parse(String(init?.body)) as {
          recipe_id: string;
          signal: FeedbackSignal;
        };
        postBodies.push(body);
        const event: FeedbackEvent = {
          id: "ev-2",
          household_id: "h1",
          recipe_id: body.recipe_id,
          signal: body.signal,
          weight: body.signal === "like" ? 1 : body.signal === "dislike" ? -1 : -0.5,
          created_at: "2026-12-17T10:05:00Z",
        };
        events = [event, ...events];
        revision += 1;
        return jsonResponse(
          { event, profile: buildProfile("h1", events, revision) },
          201,
        );
      }
      throw new Error(`unexpected request ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    expect(await screen.findByText("番茄炒蛋")).toBeInTheDocument();
    expect(await screen.findByText("喜欢 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "喜欢" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "不喜欢" }));

    await waitFor(() =>
      expect(postBodies).toEqual([{ recipe_id: "r1", signal: "dislike" }]),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "已记录「番茄炒蛋」：不喜欢，将作为下次生成计划的软偏好。",
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "不喜欢" })).toHaveAttribute(
        "aria-pressed",
        "true",
      ),
    );
    expect(screen.getByRole("button", { name: "喜欢" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(await screen.findByText("共 2 条反馈")).toBeInTheDocument();
  });

  it("requires inline confirmation before clearing the profile and cancels safely", async () => {
    let events: FeedbackEvent[] = [
      {
        id: "ev-1",
        household_id: "h1",
        recipe_id: "r1",
        signal: "too_troublesome",
        weight: -0.5,
        created_at: "2026-12-17T10:00:00Z",
      },
    ];
    let revision = 1;
    const deleteProfileCalls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/households/h1/feedback") && method === "GET") {
        return jsonResponse(events);
      }
      if (url.endsWith("/households/h1/preference-profile") && method === "GET") {
        return jsonResponse(buildProfile("h1", events, revision));
      }
      if (url.endsWith("/households/h1/preference-profile") && method === "DELETE") {
        deleteProfileCalls.push(url);
        events = [];
        revision = 0;
        return jsonResponse(buildProfile("h1", events, revision));
      }
      throw new Error(`unexpected request ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    await screen.findByText("共 1 条反馈");
    fireEvent.click(screen.getByRole("button", { name: "清空偏好档案" }));
    expect(screen.getByText("确认清空全部反馈？")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(screen.queryByText("确认清空全部反馈？")).not.toBeInTheDocument();
    expect(deleteProfileCalls).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "清空偏好档案" }));
    fireEvent.click(screen.getByRole("button", { name: "确认清空" }));

    await waitFor(() => expect(deleteProfileCalls).toHaveLength(1));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "偏好档案已清空，后续计划不再使用这些反馈。",
    );
    expect(await screen.findByText("尚未记录反馈。")).toBeInTheDocument();
    expect(screen.getByText("共 0 条反馈")).toBeInTheDocument();
  });

  it("shows a failed feedback write and keeps the action retryable", async () => {
    let failPost = true;
    let events: FeedbackEvent[] = [];
    let revision = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/households/h1/feedback") && method === "GET") {
        return jsonResponse(events);
      }
      if (url.endsWith("/households/h1/preference-profile") && method === "GET") {
        return jsonResponse(buildProfile("h1", events, revision));
      }
      if (url.endsWith("/households/h1/feedback") && method === "POST") {
        if (failPost) {
          return jsonResponse({ error: { message: "反馈写入失败" } }, 500);
        }
        const body = JSON.parse(String(init?.body)) as {
          recipe_id: string;
          signal: FeedbackSignal;
        };
        const event: FeedbackEvent = {
          id: "ev-9",
          household_id: "h1",
          recipe_id: body.recipe_id,
          signal: body.signal,
          weight: -0.5,
          created_at: "2026-12-17T10:09:00Z",
        };
        events = [event];
        revision = 1;
        return jsonResponse(
          { event, profile: buildProfile("h1", events, revision) },
          201,
        );
      }
      throw new Error(`unexpected request ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    await screen.findByText("番茄炒蛋");
    fireEvent.click(screen.getByRole("button", { name: "太麻烦" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("反馈写入失败");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "太麻烦" })).toBeEnabled(),
    );

    failPost = false;
    fireEvent.click(screen.getByRole("button", { name: "太麻烦" }));
    expect(await screen.findByText("已记录「番茄炒蛋」：太麻烦，将作为下次生成计划的软偏好。")).toBeInTheDocument();
    expect(screen.getByText("共 1 条反馈")).toBeInTheDocument();
  });
});