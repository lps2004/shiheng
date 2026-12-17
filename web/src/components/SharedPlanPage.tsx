import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { triggerDownload } from "../lib/download";
import { grams, money } from "../lib/format";
import {
  MEALS,
  MEAL_LABELS,
  SLOTS,
  SLOT_LABELS,
} from "../lib/plan";
import { formatDateTime } from "../lib/share";
import type { SharedPlanItem, SharedPlanView } from "../types";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "载入失败，请稍后重试";
}

function buildSharedGrid(view: SharedPlanView): Map<string, SharedPlanItem> {
  const grid = new Map<string, SharedPlanItem>();
  for (const day of view.days) {
    for (const item of day.items) {
      grid.set(`${day.day}-${item.meal}-${item.slot}`, item);
    }
  }
  return grid;
}

export default function SharedPlanPage({ token }: { token: string }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  useEffect(() => {
    const previousTitle = document.title;
    document.title = "食衡 · 只读共享计划";
    return () => {
      document.title = previousTitle;
    };
  }, []);

  const planQuery = useQuery({
    queryKey: ["shared-plan", token],
    queryFn: () => api.sharedPlan(token),
    retry: false,
    staleTime: 0,
  });

  const download = useMutation({
    mutationFn: () => api.downloadSharedPlanPdf(token),
    onSuccess: ({ blob, filename }) => {
      triggerDownload(blob, filename);
      setNotice("只读计划 PDF 已开始下载。");
      setDownloadError(null);
    },
    onError: (error) => {
      setNotice(null);
      setDownloadError(`PDF 下载失败：${errorMessage(error)}`);
    },
  });

  const view = planQuery.data ?? null;
  const grid = useMemo(() => (view ? buildSharedGrid(view) : new Map()), [view]);

  return (
    <div className="shared-shell">
      <header className="shared-header">
        <div className="brand">
          <h1>食衡</h1>
          <span>只读共享计划</span>
        </div>
        <div className="shared-header-actions">
          <span className="chip">只读 · 无成员隐私</span>
          {view ? (
            <button
              type="button"
              className="primary-button"
              disabled={download.isPending}
              onClick={() => download.mutate()}
            >
              {download.isPending ? "PDF 准备中…" : "下载 PDF"}
            </button>
          ) : null}
        </div>
      </header>

      <main className="shared-main">
        {planQuery.isLoading ? (
          <section className="panel shared-state" aria-live="polite">
            <h2>正在载入只读计划…</h2>
          </section>
        ) : planQuery.error ? (
          <section className="panel shared-state" role="alert">
            <h2>分享链接不可用或已失效</h2>
            <p>
              链接可能已过期、被分享者撤销或不存在，请联系分享者重新生成只读链接。
            </p>
            <button
              type="button"
              className="ghost-button"
              onClick={() => void planQuery.refetch()}
            >
              重试
            </button>
          </section>
        ) : view ? (
          <>
            <section className="panel shared-summary" aria-labelledby="shared-plan-title">
              <div className="workspace-header">
                <div>
                  <h2 id="shared-plan-title">家庭一周计划</h2>
                  <p className="workspace-title">七天 × 三餐 · 只读视图</p>
                  <p className="workspace-subtitle">
                    本页仅展示白名单内的菜单与采购摘要，不含家庭成员、过敏原、预算或内部标识。
                  </p>
                </div>
              </div>
              <div className="shared-summary-body">
                <div className="chip-row">
                  <span className="chip">版本 v{view.plan_version}</span>
                  <span className="chip">总成本 {money(Math.round(view.total_cost_cny * 100))}</span>
                  <span className="chip">有效期至 {formatDateTime(view.expires_at)}</span>
                </div>
                {notice ? (
                  <p className="success-box family-tool-notice" role="status">
                    {notice}
                  </p>
                ) : null}
                {downloadError ? (
                  <p className="inline-error family-tool-error" role="alert">
                    {downloadError}
                  </p>
                ) : null}
              </div>
            </section>

            <section
              className="panel shared-section"
              aria-labelledby="shared-menu-title"
            >
              <div className="shared-section-head">
                <h2 id="shared-menu-title">每日菜单</h2>
              </div>
              <div className="plan-board shared-plan-board" aria-label="只读共享膳食计划">
                {view.days.map((day) => (
                  <article className="day-card" key={day.day}>
                    <header>
                      <strong>第 {day.day} 天</strong>
                      <small>{day.items.length} 餐位</small>
                    </header>
                    {MEALS.map((meal) => (
                      <div className="meal-block" key={meal}>
                        <div className="meal-label">{MEAL_LABELS[meal]}</div>
                        {SLOTS.map((slot) => {
                          const item = grid.get(`${day.day}-${meal}-${slot}`);
                          return (
                            <div className="slot-row" key={slot}>
                              <span className="slot-label">{SLOT_LABELS[slot]}</span>
                              <span className={`slot-name ${item ? "" : "empty-cell"}`}>
                                {item?.recipe_name ?? "—"}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    ))}
                  </article>
                ))}
              </div>
            </section>

            <section className="panel shared-section" aria-labelledby="shared-grocery-title">
              <div className="shared-section-head">
                <h2 id="shared-grocery-title">采购摘要</h2>
                <span className="family-tool-hint">仅采购合并清单，不含库存抵扣与预算。</span>
              </div>
              {view.grocery.length === 0 ? (
                <p className="family-tool-empty">该计划没有采购数据。</p>
              ) : (
                <div className="grocery-list">
                  {view.grocery.map((item) => (
                    <div className="grocery-item" key={`${item.category}-${item.name}`}>
                      <div>
                        <strong>{item.name}</strong>
                        <small>
                          {item.category} ·{" "}
                          {item.pack_count > 0
                            ? `${item.pack_count} × ${item.pack_size_g}g · 采购 ${grams(item.purchase_g)}`
                            : "无需采购"}
                        </small>
                      </div>
                      <span className="grocery-price">
                        {money(Math.round(item.cost_cny * 100))}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <footer className="shared-footer">
              只读链接可被分享者随时撤销，过期后自动失效；本页不保存任何登录态。
            </footer>
          </>
        ) : null}
      </main>
    </div>
  );
}