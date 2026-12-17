import { readFile } from "node:fs/promises";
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

  test("G27 显式口味反馈、计划 PDF 下载、只读分享链接与公开页闭环", async ({
    page,
    context,
  }) => {
    await page.goto("/");
    await page.locator(".sidebar").getByRole("button", { name: "生成本周计划" }).click();
    await expect(page.getByText("已通过 Verifier")).toBeVisible({ timeout: 60_000 });

    // 口味反馈：对当前计划第一道菜记录喜欢 → 删除 → 再记录太麻烦 → 清空档案。
    await expect(page.getByRole("heading", { name: "口味反馈与偏好" })).toBeVisible();
    const firstRecipe = page.locator(".feedback-recipe").first();
    await expect(firstRecipe).toBeVisible();
    const recipeName = (await firstRecipe.locator("strong").innerText()).trim();
    await firstRecipe.getByRole("button", { name: "喜欢", exact: true }).click();
    await expect(page.getByText(`已记录「${recipeName}」：喜欢，将作为下次生成计划的软偏好。`)).toBeVisible();
    await expect(page.getByText("共 1 条反馈")).toBeVisible();

    await page.getByRole("button", { name: `删除对${recipeName}的反馈` }).click();
    await expect(page.getByText(/已删除对.*的一条反馈，偏好档案已重算。/)).toBeVisible();
    await expect(page.getByText("共 0 条反馈")).toBeVisible();

    await firstRecipe.getByRole("button", { name: "太麻烦" }).click();
    await expect(page.getByText(`已记录「${recipeName}」：太麻烦，将作为下次生成计划的软偏好。`)).toBeVisible();
    await page.getByRole("button", { name: "清空偏好档案" }).click();
    await page.getByRole("button", { name: "确认清空" }).click();
    await expect(page.getByText("偏好档案已清空，后续计划不再使用这些反馈。")).toBeVisible();
    await expect(page.getByText("共 0 条反馈")).toBeVisible();

    // 家庭计划 PDF 下载：检查建议文件名与真实 PDF 头部。
    const [planDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.locator(".family-tool-panel", { hasText: "导出与只读分享" }).getByRole("button", { name: "下载 PDF" }).click(),
    ]);
    expect(planDownload.suggestedFilename()).toMatch(/\.pdf$/);
    const planPath = await planDownload.path();
    expect(planPath).toBeTruthy();
    const planHead = (await readFile(planPath!)).subarray(0, 5).toString("latin1");
    expect(planHead).toBe("%PDF-");

    // 创建只读分享链接并复制/读取 URL。
    const sharePanel = page.locator(".family-tool-panel", { hasText: "导出与只读分享" });
    await sharePanel.getByRole("button", { name: "生成只读分享链接" }).click();
    await expect(page.getByText("新分享链接（仅本次显示）")).toBeVisible();
    const shareUrl = await sharePanel.getByRole("textbox", { name: "只读分享链接" }).inputValue();
    expect(shareUrl).toContain("/shared/plans/");

    // 独立公开只读页：不加载主应用框架，只展示白名单菜单/采购摘要，并可下载公开 PDF。
    const publicPage = await context.newPage();
    await publicPage.goto(shareUrl);
    await expect(publicPage).toHaveTitle("食衡 · 只读共享计划");
    await expect(publicPage.getByText("只读共享计划", { exact: true })).toBeVisible();
    await expect(publicPage.getByRole("heading", { name: "每日菜单" })).toBeVisible();
    await expect(publicPage.locator(".shared-plan-board .day-card")).toHaveCount(7);
    await expect(publicPage.getByRole("heading", { name: "采购摘要" })).toBeVisible();
    await expect(publicPage.locator(".sidebar")).toHaveCount(0);
    await expect(publicPage.locator(".topbar")).toHaveCount(0);
    await expect(publicPage.getByText("当前计划")).toHaveCount(0);

    const [sharedDownload] = await Promise.all([
      publicPage.waitForEvent("download"),
      publicPage.getByRole("button", { name: "下载 PDF" }).click(),
    ]);
    expect(sharedDownload.suggestedFilename()).toMatch(/\.pdf$/);
    const sharedPath = await sharedDownload.path();
    expect(sharedPath).toBeTruthy();
    expect((await readFile(sharedPath!)).subarray(0, 5).toString("latin1")).toBe("%PDF-");

    // 撤销分享链接后公开页立即失效，不泄露后端具体错误。
    await sharePanel.locator(".share-link-row").getByRole("button", { name: /撤销/ }).first().click();
    await expect(page.getByText("分享链接已撤销，旧链接不可再访问。")).toBeVisible();
    await expect(sharePanel.locator(".share-link-row .chip")).toContainText("已撤销");
    await publicPage.reload();
    await expect(publicPage.getByRole("heading", { name: "分享链接不可用或已失效" })).toBeVisible();
    await expect(publicPage.getByText(/请联系分享者重新生成只读链接/)).toBeVisible();
    await publicPage.close();
  });
});