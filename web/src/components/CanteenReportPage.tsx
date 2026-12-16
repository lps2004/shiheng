import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import { grams, money } from "../lib/format";
import type { CanteenReport, CanteenTaskView } from "../types";

const CANTEEN_ID = "canteen-800";
const MEAL_LABEL: Record<string, string> = {
  breakfast: "早餐",
  lunch: "午餐",
  dinner: "晚餐",
};
const SLOT_LABEL: Record<string, string> = {
  main: "主菜",
  side: "配菜",
  staple: "主食",
};
const TASK_LABEL: Record<string, string> = {
  queued: "排队中",
  running: "求解中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
};
const CONFLICT_LABEL: Record<string, string> = {
  nutrition: "营养窗口",
  cost: "预算",
  repetition: "重复限制",
  cuisine: "菜系连续",
  capacity: "产能",
  labor: "工时",
};

type Section = "menu" | "nutrition" | "capacity" | "packaging" | "constraints";

export default function CanteenReportPage() {
  const queryClient = useQueryClient();
  const [taskId, setTaskId] = useState<string | null>(null);
  const [reportId, setReportId] = useState<string | null>(null);
  const [section, setSection] = useState<Section>("menu");

  const canteen = useQuery({
    queryKey: ["canteen", CANTEEN_ID],
    queryFn: () => api.canteen(CANTEEN_ID),
  });
  const history = useQuery({
    queryKey: ["canteen-reports", CANTEEN_ID],
    queryFn: () => api.canteenReports(CANTEEN_ID),
  });
  const task = useQuery({
    queryKey: ["canteen-task", taskId],
    queryFn: () => api.canteenTask(taskId!),
    enabled: Boolean(taskId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ["succeeded", "failed", "cancelled"].includes(status)
        ? false
        : 600;
    },
  });
  const report = useQuery({
    queryKey: ["canteen-report", reportId],
    queryFn: () => api.canteenReport(reportId!),
    enabled: Boolean(reportId),
  });

  const start = useMutation({
    mutationFn: () => api.startCanteenReport(CANTEEN_ID),
    onSuccess: (created) => {
      setTaskId(created.id);
    },
  });

  const cancel = useMutation({
    mutationFn: () => api.cancelCanteenTask(taskId!),
    onSuccess: (updated) => {
      queryClient.setQueryData(["canteen-task", taskId], updated);
    },
  });

  const currentTask: CanteenTaskView | undefined = task.data;

  useEffect(() => {
    const finished = task.data;
    if (finished?.status === "succeeded" && finished.report_id) {
      setReportId(finished.report_id);
      void queryClient.invalidateQueries({ queryKey: ["canteen-reports", CANTEEN_ID] });
    }
  }, [task.data, queryClient]);

  const running =
    currentTask?.status === "queued" || currentTask?.status === "running";
  const currentReport: CanteenReport | undefined = report.data;
  const errorText =
    canteen.error?.message ??
    history.error?.message ??
    start.error?.message ??
    cancel.error?.message ??
    report.error?.message ??
    currentTask?.error;

  return (
    <main className="canteen-layout">
      <section className="panel">
        <div className="workspace-header">
          <div>
            <h2>食堂 · 28 天菜单报告</h2>
            <p className="workspace-title">
              {canteen.data?.name ?? "食堂 800 人"} · {canteen.data?.diner_count ?? 800} 人 × {canteen.data?.days ?? 28} 天
            </p>
            <p className="workspace-subtitle">
              P0 只出只读报告：菜单 / 营养 / 成本 / 产能 / 包装 / 约束。合成 fixture，不发布、不锁餐。
            </p>
          </div>
          <div className="chip-row" style={{ marginTop: 0 }}>
            <span className="chip">合成数据</span>
            <span className="chip">CP-SAT + 独立 Verifier</span>
            <span className="chip">
              {currentTask ? TASK_LABEL[currentTask.status] : "待生成"}
            </span>
          </div>
        </div>

        <div className="canteen-actions">
          <button
            className="primary-button"
            onClick={() => start.mutate()}
            disabled={running || start.isPending}
          >
            {running ? "求解中…" : "生成 28 天报告"}
          </button>
          {running ? (
            <button
              className="ghost-button"
              onClick={() => cancel.mutate()}
              disabled={cancel.isPending}
            >
              取消任务
            </button>
          ) : null}
          {currentTask && !running ? (
            <span className="ai-meta">
              任务 {currentTask.id} · {TASK_LABEL[currentTask.status]}
            </span>
          ) : null}
        </div>

        {errorText ? <div className="inline-error">{errorText}</div> : null}
      </section>

      <section className="panel canteen-history">
        <h2>报告历史</h2>
        <div className="history-list">
          {(history.data ?? []).length === 0 ? (
            <p className="workspace-subtitle">还没有报告，点击上方“生成 28 天报告”。</p>
          ) : (
            (history.data ?? []).map((row) => (
              <button
                key={row.id}
                className={`history-item ${row.id === reportId ? "active" : ""}`}
                onClick={() => setReportId(row.id)}
              >
                <span>
                  {row.id} · {row.status === "ok" ? "通过" : row.status === "infeasible" ? "无解" : "未证明"}
                </span>
                <small>
                  {row.total_cost_cents != null
                    ? `${money(row.total_cost_cents)} / ${money(row.total_budget_cents ?? 0)}`
                    : new Date(row.created_at).toLocaleString()}
                </small>
              </button>
            ))
          )}
        </div>
      </section>

      {currentReport ? (
        currentReport.status === "ok" && currentReport.summary ? (
          <CanteenReportBody
            report={currentReport}
            section={section}
            onSection={setSection}
          />
        ) : (
          <ConflictBody report={currentReport} />
        )
      ) : (
        <section className="panel">
          <div className="empty-state">
            <h3>先看一份 28 天报告</h3>
            <p>
              60 个菜品、三档餐次规则、9 项营养窗口、预算、重复限制、菜系连续、产能与工时都是硬约束；
              求解后由独立校验器复算，任何一条不通过都不会返回菜单。
            </p>
          </div>
        </section>
      )}
    </main>
  );
}

function CanteenReportBody({
  report,
  section,
  onSection,
}: {
  report: CanteenReport;
  section: Section;
  onSection: (s: Section) => void;
}) {
  const summary = report.summary!;
  const failedNutrition = report.nutrition_checks.filter((c) => !c.passed);
  return (
    <section className="panel">
      <div className="stats-row canteen-stats">
        <div className="stat">
          <span>28 天成本</span>
          <strong>{money(summary.total_cost_cents)}</strong>
          <small>预算 {money(summary.total_budget_cents)} · 使用率 {(summary.budget_utilization * 100).toFixed(1)}%</small>
        </div>
        <div className="stat">
          <span>营养达标</span>
          <strong>
            {summary.nutrition_passed}/{summary.nutrition_checks}
          </strong>
          <small>{(summary.nutrition_pass_rate * 100).toFixed(1)}%</small>
        </div>
        <div className="stat">
          <span>菜品多样性</span>
          <strong>{summary.unique_dishes}/60</strong>
          <small>共 {summary.entries} 道次</small>
        </div>
        <div className="stat">
          <span>采购 / 浪费</span>
          <strong>{summary.packaging_packs} 包</strong>
          <small>
            浪费 {grams(summary.waste_g)}（{(summary.waste_rate * 100).toFixed(2)}%）
          </small>
        </div>
      </div>

      <div className="chip-row canteen-tabs">
        {(
          [
            ["menu", "28 天菜单"],
            ["nutrition", "营养"],
            ["capacity", "产能 / 工时"],
            ["packaging", "采购包装"],
            ["constraints", "约束与一致性"],
          ] as [Section, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            className={`ghost-button ${section === key ? "active-tab" : ""}`}
            onClick={() => onSection(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {section === "menu" ? (
        <div className="canteen-menu-grid">
          {report.menu.map((day) => (
            <article key={day.day} className="day-card">
              <header>
                <strong>第 {day.day} 天</strong>
                <small>{money(day.cost_cents)}</small>
              </header>
              {day.meals.map((meal) => (
                <div key={meal.meal} className="meal-block">
                  <div className="meal-label">{MEAL_LABEL[meal.meal]}</div>
                  {meal.dishes.map((dish) => (
                    <div key={dish.dish_id} className="slot-row">
                      <span className="slot-label">{SLOT_LABEL[dish.slot]}</span>
                      <span className="slot-name">
                        {dish.name}
                        <em className="cuisine-tag">
                          {dish.cuisine === "chinese" ? "中" : "西"}
                        </em>
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </article>
          ))}
        </div>
      ) : null}

      {section === "nutrition" ? (
        <div className="canteen-section">
          <p className="workspace-subtitle">
            每餐每人 9 项营养窗口：共 {summary.nutrition_checks} 项，达标{" "}
            {summary.nutrition_passed} 项；失败 {failedNutrition.length} 项。
          </p>
          {failedNutrition.length > 0 ? (
            <div className="constraint-list">
              {failedNutrition.slice(0, 50).map((c) => (
                <div key={`${c.day}-${c.meal}-${c.nutrient}`} className="issue">
                  <strong>
                    第 {c.day} 天 · {MEAL_LABEL[c.meal]} · {c.nutrient}
                  </strong>
                  <p>
                    实际 {c.actual} {c.unit}，窗口 [{c.min_value ?? "—"},{" "}
                    {c.max_value ?? "—"}]
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="canteen-ok">全部营养窗口通过，0 项越界。</p>
          )}
        </div>
      ) : null}

      {section === "capacity" ? (
        <div className="canteen-section">
          <table className="canteen-table">
            <thead>
              <tr>
                <th>日期</th>
                <th>餐次</th>
                <th>菜品数</th>
                <th>供餐份数 / 上限</th>
                <th>工时 / 可用</th>
              </tr>
            </thead>
            <tbody>
              {report.capacity
                .filter((row) => row.servings > 0)
                .slice(0, 84)
                .map((row) => (
                  <tr key={`${row.day}-${row.meal}`}>
                    <td>第 {row.day} 天</td>
                    <td>{MEAL_LABEL[row.meal]}</td>
                    <td>{row.dishes}</td>
                    <td>
                      {row.servings} / {row.max_servings}
                    </td>
                    <td>
                      {row.labor_minutes} / {row.labor_capacity_minutes} 分钟
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {section === "packaging" ? (
        <div className="canteen-section">
          <p className="workspace-subtitle">
            28 天原料需求 → 整数包装：共 {summary.packaging_packs} 包，包装成本{" "}
            {money(summary.packaging_cost_cents)}，浪费 {grams(summary.waste_g)}。
          </p>
          <table className="canteen-table">
            <thead>
              <tr>
                <th>食材</th>
                <th>需求</th>
                <th>包装</th>
                <th>采购</th>
                <th>浪费</th>
                <th>成本</th>
              </tr>
            </thead>
            <tbody>
              {report.packaging.map((row) => (
                <tr key={row.food_id}>
                  <td>{row.name}</td>
                  <td>{grams(row.required_g)}</td>
                  <td>
                    {row.packs} × {grams(row.pack_size_g)}
                  </td>
                  <td>{grams(row.purchase_g)}</td>
                  <td>{grams(row.waste_g)}</td>
                  <td>{money(row.cost_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {section === "constraints" ? (
        <div className="canteen-section">
          <p className="workspace-subtitle">
            独立 Verifier 违规 {report.violations.length} 项；报告一致性检查{" "}
            {report.consistency_checks.filter((c) => c.passed).length}/
            {report.consistency_checks.length} 通过（{report.consistent ? "一致" : "不一致"}）；求解耗时{" "}
            {report.solve_ms} ms，状态 {report.solver_status}。
          </p>
          <div className="constraint-list">
            {report.consistency_checks.map((check) => (
              <div key={check.name} className={`issue ${check.passed ? "" : "bad"}`}>
                <strong>
                  {check.passed ? "✓" : "✗"} {check.name}
                </strong>
                <p>{check.detail}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}

function ConflictBody({ report }: { report: CanteenReport }) {
  const diagnosis = report.conflict_diagnosis;
  return (
    <section className="panel">
      <div className="workspace-header">
        <div>
          <h2>无可行菜单</h2>
          <p className="workspace-title">
            {report.status === "infeasible" ? "已证明无解" : "未证明 / 求解超时"}
          </p>
          <p className="workspace-subtitle">
            不返回任何违规菜单；以下为单约束放宽探测结果。
          </p>
        </div>
      </div>
      <div className="canteen-section">
        {diagnosis ? (
          <>
            <p className="workspace-subtitle">{diagnosis.message}</p>
            <div className="chip-row">
              {diagnosis.conflict_groups.length === 0 ? (
                <span className="chip warn">单约束放宽不足</span>
              ) : (
                diagnosis.conflict_groups.map((group) => (
                  <span key={group} className="chip warn">
                    放宽「{CONFLICT_LABEL[group] ?? group}」后可解
                  </span>
                ))
              )}
            </div>
            <div className="constraint-list">
              {diagnosis.probes.map((probe) => (
                <div key={String(probe.relax)} className="issue">
                  <strong>
                    {CONFLICT_LABEL[String(probe.relax)] ?? String(probe.relax)} ·{" "}
                    {String(probe.result)}
                  </strong>
                  <p>
                    {String(probe.wall_ms ?? "")} ms
                    {probe.status ? ` · ${String(probe.status)}` : ""}
                  </p>
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}