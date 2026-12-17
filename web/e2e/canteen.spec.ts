import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

test.describe.configure({ mode: "serial" });

test.describe("食堂 · 28 天报告全流程（真实浏览器）", () => {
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
    const feasibleRegion = page.getByRole("region", { name: "规则基线对比" });
    await page.getByRole("button", { name: "基线对比" }).click();
    await expect(feasibleRegion).toBeVisible({ timeout: 30_000 });
    await expect(feasibleRegion).toContainText("rule-cyclic-7day-v1");
    await expect(feasibleRegion).toContainText("候选：可行解");
    await expect(feasibleRegion).toContainText("不做降本结论");
    await expect(feasibleRegion.getByText("10/10 通过")).toBeVisible();
    await expect(feasibleRegion.locator("table tbody tr")).toHaveCount(5);
    await page.getByRole("button", { name: "28 天菜单" }).click();
    await expect(page.locator(".canteen-menu-grid .day-card")).toHaveCount(28);
  });

  test("下载 PDF、发布锁定、克隆新版本并对预算与午餐工时重算", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "食堂 · 28 天报告" }).click();

    const history = page.locator(".canteen-history .history-item");
    await expect(history.first()).toContainText("· 通过");
    await history.first().click();
    await expect(page.getByText("756/756")).toBeVisible({ timeout: 30_000 });

    // PDF 真实下载，校验文件名与 PDF 头。
    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "下载 PDF" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(
      /^shiheng-canteen-report-.*\.pdf$/,
    );
    const pdfPath = await download.path();
    expect(pdfPath).not.toBeNull();
    expect(readFileSync(pdfPath!, "latin1").startsWith("%PDF")).toBe(true);

    // 发布即锁定，备注回显，重算/再次发布入口消失。
    await page.getByRole("button", { name: "发布并锁定" }).click();
    await page.getByLabel("发布备注（可选）").fill("复核通过 & 归档");
    await page.getByRole("button", { name: "确认发布并锁定" }).click();
    await expect(
      page.getByText("已发布并锁定；后续修改请先克隆为新版本。"),
    ).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText(/备注：复核通过 & 归档/)).toBeVisible();
    await expect(page.getByRole("button", { name: "调整并重算" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "发布并锁定" })).toHaveCount(0);
    await expect(history.first()).toContainText("已发布");

    // 克隆为未锁定新版本，父链可回看，重算入口恢复。
    await page.getByRole("button", { name: "克隆为新版本" }).click();
    await expect(page.getByText(/已克隆为 v\d+（未锁定）/)).toBeVisible({
      timeout: 30_000,
    });
    await expect(page.locator(".report-meta-line").first()).toContainText(
      "修订 v2",
    );
    await expect(page.getByRole("button", { name: "调整并重算" })).toBeVisible();

    // 调整预算与午餐可用工时后异步重算，完成后自动切到新版本。
    await page.getByRole("button", { name: "调整并重算" }).click();
    await page.getByLabel(/总预算（元）/).fill("360000");
    await page.getByLabel(/午餐可用工时（小时）/).fill("9");
    await page.getByRole("button", { name: "开始重算" }).click();
    await expect(page.getByText("重算完成，已切换到新版本。")).toBeVisible({
      timeout: 120_000,
    });
    await expect(page.locator(".report-meta-line").first()).toContainText(
      "修订 v3",
    );
    await expect(page.locator(".report-meta-line").first()).toContainText(
      "调整 2 项",
    );
    await expect(page.getByText("756/756")).toBeVisible({ timeout: 30_000 });
    await expect(history.first()).toContainText("· v3");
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

  test("生成成本目标报告并查看规则基线对比 / 敏感性 / 口径边界", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "食堂 · 28 天报告" }).click();

    await page.getByRole("button", { name: "生成成本目标报告" }).click();
    await expect(
      page.getByText("成本目标报告生成完成，已载入新报告。"),
    ).toBeVisible({ timeout: 150_000 });
    await expect(
      page.locator(".report-meta-line", { hasText: "生成目标：" }),
    ).toContainText("成本最小化");
    await expect(page.locator(".chip", { hasText: "成本目标" })).toBeVisible();

    await page.getByRole("button", { name: "基线对比" }).click();
    const region = page.getByRole("region", { name: "规则基线对比" });
    await expect(region).toBeVisible({ timeout: 30_000 });
    await expect(region).toContainText("rule-cyclic-7day-v1");
    await expect(region).toContainText("合成 fixture");
    await expect(region).toContainText("候选：成本目标");
    await expect(region).toContainText("时限内 feasible 解不构成全局最优证明");
    await expect(region.locator(".comparison-card")).toHaveCount(3);
    await expect(region.getByText("10/10 通过")).toBeVisible();
    await expect(region.locator("table tbody tr")).toHaveCount(5);
    await expect(region).toContainText("全部食材 +5%");
    await expect(region).toContainText("谷物类 +10%");
    await expect(region).toContainText("口径与边界");
    await expect(region.locator(".comparison-raw-caveats summary")).toContainText(
      "接口原始口径",
    );
  });
});