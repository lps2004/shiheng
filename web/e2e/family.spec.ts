import { expect, test } from "@playwright/test";

test.describe("家庭 · 一周计划（真实浏览器）", () => {
  test("生成 7 天计划并展示计划板、采购清单与 AI 评审台", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator(".brand h1")).toHaveText("食衡");

    // 三个内置家庭 fixture 始终存在；智能录入创建的派生家庭会追加在后面。
    const householdNames = page.locator(".sidebar .household-button strong");
    await expect(householdNames.filter({ hasText: /^两口之家$/ })).toHaveCount(1);
    await expect(householdNames.filter({ hasText: /^四口之家$/ })).toHaveCount(1);
    await expect(householdNames.filter({ hasText: /^六口之家（含过敏）$/ })).toHaveCount(1);
    await expect(page.locator(".household-button.active")).toContainText("两口之家");

    await page.locator(".sidebar").getByRole("button", { name: "生成本周计划" }).click();

    // 生成后：状态 chip、统计卡、7 天计划板、采购清单。
    await expect(page.getByText("已通过 Verifier")).toBeVisible({ timeout: 60_000 });
    await expect(page.locator(".stats-row .stat")).toHaveCount(4);
    await expect(page.getByText("求解耗时")).toBeVisible();
    const board = page.locator(".plan-board");
    await expect(board.locator(".day-card")).toHaveCount(7);
    await expect(board.getByText("第 7 天")).toBeVisible();
    await expect(board.locator(".day-card").first().locator(".meal-block")).toHaveCount(3);
    await expect(page.getByRole("heading", { name: "采购清单" })).toBeVisible();

    // AI 评审台对当前计划可用。
    await expect(page.getByRole("heading", { name: "AI 评审台" })).toBeVisible();
    await expect(page.getByRole("button", { name: "评审" })).toBeEnabled();
    await expect(page.getByRole("button", { name: "解释" })).toBeEnabled();
    await expect(page.getByRole("button", { name: "改进" })).toBeEnabled();
  });

  test("AI 评审 / 解释 / 改进 / 运行轨迹 在浏览器里闭环（LLM 或兜底都可）", async ({ page }) => {
    await page.goto("/");
    await page.locator(".sidebar").getByRole("button", { name: "生成本周计划" }).click();
    await expect(page.getByText("已通过 Verifier")).toBeVisible({ timeout: 60_000 });

    // 评审：等待真实结果出现（LLM 3–6s；模型不可用时走 fallback 也能出结果）。
    await page.getByRole("button", { name: "评审" }).click();
    await expect(page.getByRole("heading", { name: "评审意见" })).toBeVisible({ timeout: 90_000 });
    await expect(page.locator(".ai-rail .ai-rail-header .source-badge").first()).toContainText(/LLM|兜底/);
    await expect(page.locator(".ai-block").first()).toContainText(/qwen2\.5:7b|fake-qwen|· run/);

    // 解释。
    await page.getByRole("button", { name: "解释" }).click();
    await expect(page.getByRole("heading", { name: "计划解释" })).toBeVisible({ timeout: 90_000 });
    await expect(page.locator(".ai-block").filter({ hasText: "计划解释" })).toContainText(/LLM|兜底/);

    // 运行轨迹：评审和解释都已写入 ai_runs（在改进换版本之前查当前计划）。
    await page.getByRole("button", { name: "刷新" }).click();
    const runs = page.locator(".ai-block").filter({ hasText: "运行轨迹" });
    await expect(runs.locator(".history-item").first()).toContainText(/critique|explanation/);
    await expect(runs.getByText("尚无记录")).toHaveCount(0);

    // 改进：先复用 Critic 缓存，再由 CP-SAT 重规划 + Verifier 放行。
    await page.getByRole("button", { name: "改进" }).click();
    await expect(page.getByRole("heading", { name: "改进结果" })).toBeVisible({ timeout: 120_000 });
    await expect(
      page.locator(".ai-block").filter({ hasText: "改进结果" }).locator(".chip").first(),
    ).toContainText(/已生成新版本|保留原计划/);
    await expect(page.getByText(/新计划|保留原计划/).first()).toBeVisible();
  });
});