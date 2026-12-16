import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import IntakePage from "./IntakePage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const households = [
  { id: "h1", name: "两口之家", members: 2, weekly_budget_cny: 500, inventory_lots: 25 },
  { id: "h4", name: "四口之家", members: 4, weekly_budget_cny: 700, inventory_lots: 25 },
];

const householdDetail = {
  id: "h1",
  name: "两口之家",
  members: [
    { id: "h1-m1", name: "丈夫", age: 32, sex: "male", allergies: [], diet_pattern: "omnivore" },
    { id: "h1-m2", name: "妻子", age: 30, sex: "female", allergies: [], diet_pattern: "omnivore" },
  ],
  weekly_budget_cny: 500,
  equipment: ["pot", "wok", "rice_cooker"],
  max_cook_minutes: 40,
  currency: "CNY",
};

const draftNeedsClarification = {
  household_id: "h1",
  allergies: [{ member_id: null, allergen: "egg", confidence: 0.92 }],
  unknown_allergens: [],
  weekly_budget_cny: 697.67,
  diet_pattern: null,
  equipment: null,
  max_cook_minutes: 30,
  preferences: ["少辣"],
  confidence: { allergies: 0.92, weekly_budget_cny: 0.6 },
  missing_fields: [],
  source: "llm",
};

const questions = [
  {
    question_id: "q-r1-allergy-member-egg-0",
    field: "allergies.egg",
    question: "谁对「鸡蛋」过敏？请选择具体成员，或选择全家。",
    options: ["丈夫(h1-m1)", "妻子(h1-m2)", "全家"],
    impact: "high",
    round: 1,
    reason: "allergy_member_ambiguous",
  },
  {
    question_id: "q-r1-budget",
    field: "weekly_budget_cny",
    question: "你说的预算折算为每周 ¥698，确认吗？",
    options: ["确认 ¥698/周", "沿用当前家庭预算 ¥500/周"],
    impact: "medium",
    round: 1,
    reason: "budget_low_confidence",
  },
];

const needsClarification = {
  status: "needs_clarification",
  round: 1,
  draft: draftNeedsClarification,
  questions,
  guardrail_flags: [],
  meta: {
    run_id: "airun-intake-1",
    source: "llm",
    fallback_reason: null,
    latency_ms: 8199,
    model: "qwen2.5:7b",
    prompt_tokens: 978,
    completion_tokens: 108,
  },
};

const draftReady = {
  ...draftNeedsClarification,
  allergies: [{ member_id: "h1-m1", allergen: "egg", confidence: 1.0 }],
  missing_fields: ["diet_pattern", "equipment"],
};

const ready = {
  ...needsClarification,
  status: "ready",
  draft: draftReady,
  questions: [],
};

const committed = {
  household_id: "hx-abc123",
  base_household_id: "h1",
  name: "两口之家 · 鸡蛋过敏（派生）",
  members: 2,
  weekly_budget_cny: 697.67,
  equipment: ["oven"],
  max_cook_minutes: 30,
  allergies: { "h1-m1": ["egg"] },
};

function renderPage(onUseHousehold = vi.fn()) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <IntakePage
        households={households}
        defaultHouseholdId="h1"
        onUseHousehold={onUseHousehold}
      />
    </QueryClientProvider>,
  );
  return { onUseHousehold };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("IntakePage", () => {
  it("runs understand → clarify (option + free text) → ready draft → commit and hands off the new household", async () => {
    let clarifyBody: Record<string, unknown> | null = null;
    let commitBody: Record<string, unknown> | null = null;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1") && (!init?.method || init.method === "GET")) {
        return jsonResponse(householdDetail);
      }
      if (url.endsWith("/intake/understand") && init?.method === "POST") {
        expect(JSON.parse(String(init.body))).toEqual({
          household_id: "h1",
          text: "家里4口人，月预算3000元，儿子对鸡蛋过敏，不吃辣，有烤箱，做饭30分钟以内",
        });
        return jsonResponse(needsClarification);
      }
      if (url.endsWith("/intake/clarify") && init?.method === "POST") {
        clarifyBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        return jsonResponse(ready);
      }
      if (url.endsWith("/intake/commit") && init?.method === "POST") {
        commitBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        return jsonResponse(committed);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { onUseHousehold } = renderPage();
    expect(screen.getByLabelText("基于现有家庭")).toHaveValue("h1");

    fireEvent.change(screen.getByLabelText("描述饮食约束"), {
      target: {
        value: "家里4口人，月预算3000元，儿子对鸡蛋过敏，不吃辣，有烤箱，做饭30分钟以内",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始理解" }));

    await waitFor(() => expect(screen.getByText("第 1 轮澄清")).toBeInTheDocument());
    expect(
      screen.getByText("谁对「鸡蛋」过敏？请选择具体成员，或选择全家。"),
    ).toBeInTheDocument();
    expect(screen.getByText(/已确认 0\/2 项/)).toBeInTheDocument();
    const submitClarify = screen.getByRole("button", { name: "提交澄清回答" });
    expect(submitClarify).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "丈夫(h1-m1)" }));
    expect(screen.getByRole("button", { name: "丈夫(h1-m1)" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.change(screen.getByLabelText("自定义回答：你说的预算折算为每周 ¥698，确认吗？"), {
      target: { value: "每月3000元，按周折算" },
    });
    expect(submitClarify).toBeEnabled();
    fireEvent.click(submitClarify);

    await waitFor(() => expect(screen.getByText("约束草稿")).toBeInTheDocument());
    expect(clarifyBody).toMatchObject({
      household_id: "h1",
      round: 1,
      draft: draftNeedsClarification,
      questions,
      answers: [
        { question_id: "q-r1-allergy-member-egg-0", answer: "丈夫(h1-m1)" },
        { question_id: "q-r1-budget", answer: "每月3000元，按周折算" },
      ],
    });
    expect(screen.getByText("丈夫（h1-m1） · 鸡蛋")).toBeInTheDocument();
    expect(screen.getByText("¥697.67/周")).toBeInTheDocument();
    expect(screen.getByText("少辣")).toBeInTheDocument();
    expect(screen.getByText("LLM 提议 + 规则落地校验")).toBeInTheDocument();
    expect(screen.getByText("待补充 · 饮食模式")).toBeInTheDocument();
    expect(screen.getByText("待补充 · 厨具")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "确认并创建新家庭" }));

    await waitFor(() => expect(screen.getByText("已创建派生家庭")).toBeInTheDocument());
    expect(commitBody).toMatchObject({ draft: draftReady });
    expect(screen.getByText("两口之家 · 鸡蛋过敏（派生）")).toBeInTheDocument();
    expect(screen.getByText("h1-m1：鸡蛋")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "去生成一周计划" }));
    expect(onUseHousehold).toHaveBeenCalledWith("hx-abc123");
  });

  it("shows the needs_form fallback without any commit action and can reset the description", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1")) return jsonResponse(householdDetail);
      if (url.endsWith("/intake/understand") && init?.method === "POST") {
        return jsonResponse({
          ...needsClarification,
          status: "needs_form",
          round: 2,
          questions: [],
        });
      }
      throw new Error(`unexpected request ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage();
    fireEvent.change(screen.getByLabelText("描述饮食约束"), {
      target: { value: "随便吃点" },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始理解" }));

    await waitFor(() => expect(screen.getByText("需要表单或更明确的描述")).toBeInTheDocument());
    expect(screen.getByText("needs_form")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "确认并创建新家庭" })).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/intake/commit"))).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "重新描述" }));
    expect(screen.getByText("把“家里的要求”说成约束草稿")).toBeInTheDocument();
  });

  it("shows guardrail HTTP 400 errors from understand and keeps the text editable", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1")) return jsonResponse(householdDetail);
      if (url.endsWith("/intake/understand") && init?.method === "POST") {
        return jsonResponse(
          { detail: "输入命中安全规则：涉及医疗诊断建议，请改用通用饮食描述。" },
          400,
        );
      }
      throw new Error(`unexpected request ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage();
    fireEvent.change(screen.getByLabelText("描述饮食约束"), {
      target: { value: "帮我诊断一下糖尿病该吃什么药" },
    });
    fireEvent.click(screen.getByRole("button", { name: "开始理解" }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "输入命中安全规则：涉及医疗诊断建议，请改用通用饮食描述。",
      ),
    );
    expect(screen.getByLabelText("描述饮食约束")).toHaveValue("帮我诊断一下糖尿病该吃什么药");
    expect(screen.getByRole("button", { name: "开始理解" })).toBeEnabled();
    expect(screen.getByText("把“家里的要求”说成约束草稿")).toBeInTheDocument();
  });
});