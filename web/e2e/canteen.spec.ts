import { expect, test } from "@playwright/test";

test.describe.configure({ mode: "serial" });

test.describe("食堂 · 28 天只读报告（真实浏览器）", () => {
  test("切到食堂视图，生成异步任务并查看 28 天菜单 / 营养 / 一致性 / 历史", async ({ page }) => {
    await page.goto("/");

    await page.getByRole("button", { name: "食堂 · 28 天报告" }).click();
    await expect(page.locator(".canteen-layout h2").first()).toHaveText("食堂 · 28 天菜单报告");
    await expect(page.getByText("合成数据").first()).toBeVisible();

    await page.getByRole("button", { name: "生成 28 天报告" }).click();

    // 异步任务完成后统计卡出现：营养 756/756、成本卡、28 天菜单。
    await expect(page.getByText("756/756")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByText("28 天成本")).toBeVisible();
    await expect(page.locator(".canteen-menu-grid .day-card")).toHaveCount(28);
    await expect(page.locator(".canteen-menu-grid").getByText("第 1 天")).toBeVisible();
    await expect(page.locator(".canteen-menu-grid").getByText("第 28 天")).toBeVisible();

    // 营养 tab：756 项全部通过。
    await page.getByRole("button", { name: "营养" }).click();
    await expect(page.getByText("全部营养窗口通过，0 项越界。")).toBeVisible();

    // 约束与一致性 tab：Verifier 0 违规、6/6 一致性通过。
    await page.getByRole("button", { name: "约束与一致性" }).click();
    await expect(page.getByText(/独立 Verifier 违规 0 项/)).toBeVisible();
    await expect(page.getByText(/报告一致性检查 6\/6 通过/)).toBeVisible();

    // 产能 / 工时 tab：至少有逐餐行。
    await page.getByRole("button", { name: "产能 / 工时" }).click();
    await expect(page.locator(".canteen-table tbody tr").first()).toBeVisible();

    // 历史列表出现刚才的报告，且可点击回看。
    const history = page.locator(".canteen-history .history-item");
    await expect(history.first()).toContainText("· 通过");
    await history.first().click();
    await page.getByRole("button", { name: "28 天菜单" }).click();
    await expect(page.locator(".canteen-menu-grid .day-card")).toHaveCount(28);
  });

  test("窄屏（手机宽度）下顶栏切换仍可用", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");

    // 窄屏下顶栏导航换行但仍显示。
    const canteenTab = page.getByRole("button", { name: "食堂 · 28 天报告" });
    await expect(canteenTab).toBeVisible();
    await canteenTab.click();
    await expect(page.locator(".canteen-layout h2").first()).toHaveText("食堂 · 28 天菜单报告");

    // 历史里已有上一测试生成的报告；点开后统计卡可见。
    const history = page.locator(".canteen-history .history-item").first();
    await expect(history).toContainText("· 通过");
    await history.click();
    await expect(page.getByText("756/756")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("28 天成本")).toBeVisible();
  });
});