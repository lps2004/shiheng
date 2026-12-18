import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import { grams, money, shortId } from "../lib/format";
import type {
  CanteenObjectiveMode,
  CanteenRecalculationRequest,
  CanteenReport,
  CanteenTaskView,
  FairnessView,
  MenuCostProfile,
} from "../types";

const DEFAULT_CANTEEN_ID = "canteen-800";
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
const OBJECTIVE_LABEL: Record<CanteenObjectiveMode, string> = {
  feasible: "可行解",
  cost: "成本最小化",
};
const BASELINE_SCENARIO_LABEL: Record<string, string> = {
  all_plus_5pct: "全部食材 +5%",
  all_minus_5pct: "全部食材 −5%",
  protein_plus_10pct: "蛋白类 +10%",
  vegetable_plus_10pct: "蔬菜类 +10%",
  grain_plus_10pct: "谷物类 +10%",
};
const FAIRNESS_ROWS: { key: keyof FairnessView; label: string }[] = [
  { key: "same_fixture_catalog", label: "同一 fixture 菜品目录" },
  { key: "same_parameter_snapshot", label: "同一参数快照" },
  { key: "same_meal_rules", label: "同一餐次规则" },
  { key: "same_nutrition_standards", label: "同一营养标准" },
  { key: "same_budget_limits", label: "同一预算上限" },
  { key: "same_capacity_labor_limits", label: "同一产能 / 工时上限" },
  { key: "same_repetition_cuisine_rules", label: "同一重复与菜系规则" },
  { key: "same_diner_count_days", label: "同一人数与天数" },
  { key: "both_independently_verified", label: "双方独立验证通过" },
  { key: "nutrition_equivalent", label: "营养窗口等价" },
];

type Section =
  | "menu"
  | "comparison"
  | "nutrition"
  | "capacity"
  | "packaging"
  | "constraints";
type TaskKind = "generate" | "recalculate";

interface TaskContext {
  taskId: string;
  canteenId: string;
  originReportId: string | null;
  kind: TaskKind;
  objective?: CanteenObjectiveMode;
}

interface Notice {
  canteenId: string;
  reportId: string;
  text: string;
}

interface ActionError {
  canteenId: string;
  reportId: string | null;
  message: string;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请稍后重试";
}

function formatTimestamp(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function currentBudgetLabel(report: CanteenReport): string {
  if (report.parameters?.total_budget_cny) {
    return `${report.parameters.total_budget_cny} 元`;
  }
  if (report.summary) {
    return `${(report.summary.total_budget_cents / 100).toFixed(2)} 元`;
  }
  return "—";
}

function currentLunchHours(report: CanteenReport): number | null {
  const lunch = report.parameters?.capacities?.find(
    (item) => item.meal_type === "lunch",
  );
  return lunch?.available_hours ?? null;
}

function buildRecalculationPayload(
  budgetText: string,
  hoursText: string,
): { payload?: CanteenRecalculationRequest; error?: string } {
  const payload: CanteenRecalculationRequest = {};
  const budget = budgetText.trim();
  if (budget) {
    if (!/^\d+(\.\d{1,2})?$/.test(budget)) {
      return { error: "总预算需为大于 0 的金额（最多两位小数）。" };
    }
    const amount = Number(budget);
    if (!Number.isFinite(amount) || amount <= 0 || amount > 1_000_000_000) {
      return { error: "总预算需大于 0 且不超过 1000000000 元。" };
    }
    payload.budget = { total_budget_cny: budget };
  }
  const hours = hoursText.trim();
  if (hours) {
    const value = Number(hours);
    if (!Number.isFinite(value) || value <= 0 || value > 24) {
      return { error: "午餐可用工时需为大于 0 且不超过 24 的小时数。" };
    }
    payload.capacities = [{ meal_type: "lunch", available_hours: value }];
  }
  if (!payload.budget && !payload.capacities) {
    return { error: "请至少填写一项调整（总预算或午餐可用工时）。" };
  }
  return { payload };
}

function formatRatio(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function formatSignedPercent(value: number): string {
  return `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}%`;
}

function formatSignedMoney(cents: number): string {
  return `${cents >= 0 ? "+" : "−"}${money(Math.abs(cents))}`;
}

function profileSummary(profile: MenuCostProfile): string {
  return `${profile.entries} 道次 · ${profile.unique_dishes} 个菜品 · 成本检查 ${profile.cost_checks} · 产能检查 ${profile.capacity_checks}`;
}

export default function CanteenReportPage() {
  const queryClient = useQueryClient();
  const [canteenId, setCanteenId] = useState(DEFAULT_CANTEEN_ID);
  const [taskContext, setTaskContext] = useState<TaskContext | null>(null);
  const [reportId, setReportId] = useState<string | null>(null);
  const [section, setSection] = useState<Section>("menu");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [actionError, setActionError] = useState<ActionError | null>(null);
  const activeCanteenRef = useRef(canteenId);
  const selectedReportIdRef = useRef<string | null>(null);
  useEffect(() => {
    selectedReportIdRef.current = reportId;
  }, [reportId]);

  const clearActionError = () => setActionError(null);
  const showActionError = (
    targetCanteenId: string,
    targetReportId: string | null,
    error: unknown,
  ) => {
    if (
      activeCanteenRef.current === targetCanteenId &&
      selectedReportIdRef.current === targetReportId
    ) {
      setActionError({
        canteenId: targetCanteenId,
        reportId: targetReportId,
        message: errorMessage(error),
      });
    }
  };

  const canteens = useQuery({
    queryKey: ["canteens"],
    queryFn: () => api.canteens(),
  });
  const canteen = useQuery({
    queryKey: ["canteen", canteenId],
    queryFn: () => api.canteen(canteenId),
  });
  const history = useQuery({
    queryKey: ["canteen-reports", canteenId],
    queryFn: () => api.canteenReports(canteenId),
  });
  const task = useQuery({
    queryKey: ["canteen-task", taskContext?.taskId],
    queryFn: () => api.canteenTask(taskContext!.taskId),
    enabled: Boolean(taskContext),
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
    mutationFn: ({
      canteenId: targetCanteenId,
      objective,
    }: {
      canteenId: string;
      objective: CanteenObjectiveMode;
    }) => api.startCanteenReport(targetCanteenId, objective),
    onMutate: () => {
      clearActionError();
      setNotice(null);
    },
    onSuccess: (created, variables) => {
      if (activeCanteenRef.current !== variables.canteenId) return;
      setTaskContext({
        taskId: created.id,
        canteenId: variables.canteenId,
        originReportId: selectedReportIdRef.current,
        kind: "generate",
        objective: variables.objective,
      });
    },
    onError: (error, variables) => {
      showActionError(
        variables.canteenId,
        selectedReportIdRef.current,
        error,
      );
    },
  });

  const cancel = useMutation({
    mutationFn: ({ taskId }: { taskId: string; canteenId: string }) =>
      api.cancelCanteenTask(taskId),
    onMutate: () => {
      clearActionError();
    },
    onSuccess: (updated, variables) => {
      queryClient.setQueryData(["canteen-task", variables.taskId], updated);
    },
    onError: (error, variables) => {
      showActionError(
        variables.canteenId,
        selectedReportIdRef.current,
        error,
      );
    },
  });

  const pdf = useMutation({
    mutationFn: ({
      reportId: targetId,
    }: {
      reportId: string;
      canteenId: string;
    }) => api.downloadCanteenReportPdf(targetId),
    onMutate: () => {
      clearActionError();
    },
    onSuccess: ({ blob, filename }) => {
      triggerDownload(blob, filename);
    },
    onError: (error, variables) => {
      showActionError(variables.canteenId, variables.reportId, error);
    },
  });

  const publish = useMutation({
    mutationFn: ({
      reportId: targetId,
      note,
    }: {
      reportId: string;
      note: string;
      canteenId: string;
    }) => api.publishCanteenReport(targetId, note),
    onMutate: () => {
      clearActionError();
      setNotice(null);
    },
    onSuccess: (updated, variables) => {
      queryClient.setQueryData(["canteen-report", variables.reportId], updated);
      void queryClient.invalidateQueries({
        queryKey: ["canteen-reports", variables.canteenId],
      });
      if (
        activeCanteenRef.current === variables.canteenId &&
        selectedReportIdRef.current === variables.reportId
      ) {
        setNotice({
          canteenId: variables.canteenId,
          reportId: variables.reportId,
          text: "已发布并锁定；后续修改请先克隆为新版本。",
        });
      }
    },
    onError: (error, variables) => {
      showActionError(variables.canteenId, variables.reportId, error);
    },
  });

  const clone = useMutation({
    mutationFn: ({ reportId: targetId }: { reportId: string; canteenId: string }) =>
      api.cloneCanteenReport(targetId),
    onMutate: () => {
      clearActionError();
      setNotice(null);
    },
    onSuccess: (created, variables) => {
      queryClient.setQueryData(["canteen-report", created.id], created);
      void queryClient.invalidateQueries({
        queryKey: ["canteen-reports", variables.canteenId],
      });
      if (
        activeCanteenRef.current === variables.canteenId &&
        selectedReportIdRef.current === variables.reportId
      ) {
        setReportId(created.id);
        setNotice({
          canteenId: variables.canteenId,
          reportId: created.id,
          text: `已克隆为 v${created.version}（未锁定）；可继续调整重算或发布。`,
        });
      }
    },
    onError: (error, variables) => {
      showActionError(variables.canteenId, variables.reportId, error);
    },
  });

  const recalculate = useMutation({
    mutationFn: ({
      reportId: targetId,
      payload,
    }: {
      reportId: string;
      payload: CanteenRecalculationRequest;
      canteenId: string;
    }) => api.recalculateCanteenReport(targetId, payload),
    onMutate: () => {
      clearActionError();
      setNotice(null);
    },
    onSuccess: (created, variables) => {
      if (activeCanteenRef.current !== variables.canteenId) return;
      setTaskContext({
        taskId: created.id,
        canteenId: variables.canteenId,
        originReportId: variables.reportId,
        kind: "recalculate",
      });
    },
    onError: (error, variables) => {
      showActionError(variables.canteenId, variables.reportId, error);
    },
  });

  const currentTask: CanteenTaskView | undefined =
    task.data?.id === taskContext?.taskId &&
    taskContext?.canteenId === canteenId &&
    task.data?.canteen_id === canteenId
      ? task.data
      : undefined;

  useEffect(() => {
    const finished = task.data;
    if (!finished || !taskContext || finished.id !== taskContext.taskId) return;
    if (taskContext.canteenId !== activeCanteenRef.current) return;
    if (finished.canteen_id !== taskContext.canteenId) return;
    if (finished.status === "succeeded" && finished.report_id) {
      const nextReportId = finished.report_id;
      const finishedCanteenId = taskContext.canteenId;
      void queryClient.invalidateQueries({
        queryKey: ["canteen-reports", finishedCanteenId],
      });
      if (selectedReportIdRef.current === taskContext.originReportId) {
        setReportId(nextReportId);
        setNotice({
          canteenId: finishedCanteenId,
          reportId: nextReportId,
          text:
            taskContext.kind === "recalculate"
              ? "重算完成，已切换到新版本。"
              : taskContext.objective === "cost"
                ? "成本目标报告生成完成，已载入新报告。"
                : "生成完成，已载入新报告。",
        });
      }
    }
  }, [task.data, taskContext, queryClient]);

  const running =
    Boolean(taskContext) &&
    taskContext?.canteenId === canteenId &&
    (!currentTask ||
      currentTask.status === "queued" ||
      currentTask.status === "running");
  const activeGenerateObjective: CanteenObjectiveMode | null =
    running && taskContext?.kind === "generate"
      ? (taskContext.objective ?? "feasible")
      : null;
  const reportActionPending =
    publish.isPending || clone.isPending || recalculate.isPending;
  const actionsLocked = running || reportActionPending || start.isPending;
  const currentReport: CanteenReport | undefined =
    report.data?.canteen_id === canteenId ? report.data : undefined;
  const errorText =
    canteens.error?.message ??
    canteen.error?.message ??
    history.error?.message ??
    report.error?.message ??
    (actionError &&
    actionError.canteenId === canteenId &&
    actionError.reportId === reportId
      ? actionError.message
      : null) ??
    currentTask?.error;
  const currentNotice =
    notice &&
    notice.canteenId === canteenId &&
    notice.reportId === reportId
      ? notice.text
      : null;
  const canteenOptions = canteens.data ?? (canteen.data ? [canteen.data] : []);

  const selectCanteen = (nextCanteenId: string) => {
    if (nextCanteenId === canteenId) return;
    activeCanteenRef.current = nextCanteenId;
    selectedReportIdRef.current = null;
    setCanteenId(nextCanteenId);
    setTaskContext(null);
    setReportId(null);
    setSection("menu");
    setNotice(null);
    setActionError(null);
  };

  const selectReport = (id: string) => {
    setReportId(id);
    setNotice(null);
    setActionError(null);
  };

  const handleGenerate = (objective: CanteenObjectiveMode) => {
    clearActionError();
    setNotice(null);
    start.mutate({ canteenId, objective });
  };

  const handlePublish = (targetId: string, note: string) => {
    publish.mutate({ reportId: targetId, note, canteenId });
  };

  const handleClone = (targetId: string) => {
    clone.mutate({ reportId: targetId, canteenId });
  };

  const handleRecalculate = (
    targetId: string,
    payload: CanteenRecalculationRequest,
  ) => {
    recalculate.mutate({ reportId: targetId, payload, canteenId });
  };

  return (
    <main className="canteen-layout">
      <section className="panel">
        <div className="workspace-header">
          <div>
            <h2>食堂 · 28 天菜单报告</h2>
            <p className="workspace-title">
              {canteen.data?.name ?? "食堂 800 人"} ·{" "}
              {canteen.data?.diner_count ?? 800} 人 × {canteen.data?.days ?? 28} 天
            </p>
            <p className="workspace-subtitle">
              菜单 / 营养 / 成本 / 产能 / 包装 / 约束；支持 PDF 导出、调参重算、发布锁定、克隆版本、成本目标生成与规则基线对比。合成 fixture。
            </p>
          </div>
          <div className="chip-row" style={{ marginTop: 0 }}>
            <span className="chip">合成数据</span>
            <span className="chip">
              {canteen.data?.region_label ?? "全国基准（合成）"} ·{" "}
              {canteen.data?.region ?? "CN"}
            </span>
            <span className="chip">CP-SAT + 独立 Verifier</span>
            <span className="chip">
              {start.isPending
                ? "提交中…"
                : currentTask
                  ? TASK_LABEL[currentTask.status]
                  : taskContext
                    ? "排队中"
                    : "待生成"}
            </span>
          </div>
        </div>

        <div className="canteen-selector-bar">
          <label className="canteen-field">
            <span className="field-label">食堂配置（合成）</span>
            <select
              aria-label="选择食堂"
              className="text-input"
              value={canteenId}
              onChange={(event) => selectCanteen(event.target.value)}
              disabled={canteenOptions.length <= 1}
            >
              {canteenOptions.length === 0 ? (
                <option value={canteenId}>正在加载食堂列表…</option>
              ) : null}
              {canteenOptions.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {item.region_label}（{item.region}）
                </option>
              ))}
            </select>
            <span className="field-hint">
              切换食堂会清空当前报告、任务与提示；区域价格为合成示例系数，非真实地区市场价。
            </span>
          </label>
        </div>

        <div className="canteen-actions">
          <button
            className="primary-button"
            onClick={() => handleGenerate("feasible")}
            disabled={actionsLocked}
          >
            {running && taskContext?.kind === "recalculate"
              ? "重算进行中…"
              : activeGenerateObjective === "feasible"
                ? "求解中…"
                : "生成 28 天报告"}
          </button>
          <button
            className="ghost-button"
            onClick={() => handleGenerate("cost")}
            disabled={actionsLocked}
          >
            {activeGenerateObjective === "cost"
              ? "成本目标求解中…"
              : "生成成本目标报告"}
          </button>
          {running ? (
            <button
              className="ghost-button"
              onClick={() =>
                taskContext &&
                cancel.mutate({
                  taskId: taskContext.taskId,
                  canteenId: taskContext.canteenId,
                })
              }
              disabled={cancel.isPending}
            >
              取消任务
            </button>
          ) : null}
          {currentTask && !running ? (
            <span className="ai-meta">
              任务 {currentTask.id} · {TASK_LABEL[currentTask.status]}
              {taskContext?.originReportId
                ? ` · 来源 ${shortId(taskContext.originReportId)}`
                : ""}
            </span>
          ) : null}
        </div>

        {errorText ? (
          <div className="inline-error" role="alert">
            {errorText}
          </div>
        ) : null}
      </section>

      <section className="panel canteen-history">
        <h2>报告历史</h2>
        <div className="history-list">
          {(history.data ?? []).length === 0 ? (
            <p className="workspace-subtitle">
              还没有报告，点击上方“生成 28 天报告”。
            </p>
          ) : (
            (history.data ?? []).map((row) => (
              <button
                key={row.id}
                className={`history-item ${row.id === reportId ? "active" : ""}`}
                onClick={() => selectReport(row.id)}
              >
                <span className="history-item-main">
                  <span>
                    {row.id} ·{" "}
                    {row.status === "ok"
                      ? "通过"
                      : row.status === "infeasible"
                        ? "无解"
                        : "未证明"}{" "}
                    · v{row.version ?? 1}
                  </span>
                  <span
                    className={`chip ${row.locked ? "published" : "draft"}`}
                  >
                    {row.locked ? "已发布" : "草稿"}
                  </span>
                </span>
                <small>
                  {row.total_cost_cents != null
                    ? `${money(row.total_cost_cents)} / ${money(row.total_budget_cents ?? 0)}`
                    : new Date(row.created_at).toLocaleString()}
                  {row.parent_report_id
                    ? ` · 父 ${shortId(row.parent_report_id)}`
                    : ""}
                </small>
              </button>
            ))
          )}
        </div>
      </section>

      {currentReport ? (
        <>
          <ReportToolbar
            key={currentReport.id}
            report={currentReport}
            busy={actionsLocked}
            taskRunning={running}
            pdfPending={pdf.isPending}
            publishPending={publish.isPending}
            clonePending={clone.isPending}
            recalcPending={recalculate.isPending}
            notice={currentNotice}
            onDownloadPdf={() =>
              pdf.mutate({ reportId: currentReport.id, canteenId })
            }
            onPrint={() => window.print()}
            onPublish={(note) => handlePublish(currentReport.id, note)}
            onClone={() => handleClone(currentReport.id)}
            onRecalculate={(payload) =>
              handleRecalculate(currentReport.id, payload)
            }
            onOpenReport={selectReport}
          />
          {currentReport.status === "ok" && currentReport.summary ? (
            <CanteenReportBody
              report={currentReport}
              section={section}
              onSection={setSection}
            />
          ) : (
            <ConflictBody report={currentReport} />
          )}
        </>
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

function ReportToolbar({
  report,
  busy,
  taskRunning,
  pdfPending,
  publishPending,
  clonePending,
  recalcPending,
  notice,
  onDownloadPdf,
  onPrint,
  onPublish,
  onClone,
  onRecalculate,
  onOpenReport,
}: {
  report: CanteenReport;
  busy: boolean;
  taskRunning: boolean;
  pdfPending: boolean;
  publishPending: boolean;
  clonePending: boolean;
  recalcPending: boolean;
  notice: string | null;
  onDownloadPdf: () => void;
  onPrint: () => void;
  onPublish: (note: string) => void;
  onClone: () => void;
  onRecalculate: (payload: CanteenRecalculationRequest) => void;
  onOpenReport: (id: string) => void;
}) {
  const [publishOpen, setPublishOpen] = useState(false);
  const [publishNote, setPublishNote] = useState("");
  const [recalcOpen, setRecalcOpen] = useState(false);
  const [budgetText, setBudgetText] = useState("");
  const [lunchHoursText, setLunchHoursText] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const objectiveMode: CanteenObjectiveMode = report.objective_mode ?? "feasible";
  const isLocked = report.locked || report.published_at !== null;
  const releasable =
    report.status === "ok" && report.consistent && report.summary !== null;
  const lunchHours = currentLunchHours(report);

  const submitPublish = (event: FormEvent) => {
    event.preventDefault();
    onPublish(publishNote);
  };

  const submitRecalc = (event: FormEvent) => {
    event.preventDefault();
    const result = buildRecalculationPayload(budgetText, lunchHoursText);
    if (result.error || !result.payload) {
      setFormError(result.error ?? "请检查调整内容。");
      return;
    }
    setFormError(null);
    onRecalculate(result.payload);
  };

  return (
    <section className="panel canteen-report-toolbar" aria-label="报告操作">
      <div className="report-heading">
        <div>
          <h3>{report.id}</h3>
          <p className="report-meta-line">
            修订 v{report.version ?? 1}
            {report.parent_report_id ? (
              <>
                {" · 父报告 "}
                <button
                  type="button"
                  className="link-button"
                  onClick={() => onOpenReport(report.parent_report_id!)}
                >
                  {shortId(report.parent_report_id)}
                </button>
              </>
            ) : null}
            {" · "}
            {(report.adjustments ?? []).length > 0
              ? `调整 ${report.adjustments.length} 项`
              : "无调整"}
          </p>
          <p className="report-meta-line">
            生成目标：<strong>{OBJECTIVE_LABEL[objectiveMode]}</strong>
            {objectiveMode === "cost"
              ? " · CP-SAT 成本目标（时限内可行解，非全局最优证明）"
              : " · 未启用成本目标（成本差异仅作探索）"}
          </p>
          <p className="report-meta-line">
            发布状态：
            {isLocked ? (
              <>
                <strong>已发布并锁定</strong> · 发布时间{" "}
                {formatTimestamp(report.published_at)}
                {report.publication_note
                  ? ` · 备注：${report.publication_note}`
                  : ""}
              </>
            ) : (
              "草稿（未发布）"
            )}
          </p>
        </div>
        <div className="chip-row" style={{ marginTop: 0 }}>
          <span className={`chip ${isLocked ? "published" : "draft"}`}>
            {isLocked ? "已发布并锁定" : "草稿"}
          </span>
          <span className="chip">v{report.version ?? 1}</span>
          <span
            className={`chip ${objectiveMode === "cost" ? "published" : ""}`}
          >
            {objectiveMode === "cost" ? "成本目标" : "可行解"}
          </span>
        </div>
      </div>

      {notice ? (
        <p className="action-notice" role="status">
          {notice}
        </p>
      ) : null}

      <div className="canteen-actions report-actions">
        <button
          className="ghost-button"
          onClick={onDownloadPdf}
          disabled={pdfPending}
        >
          {pdfPending ? "导出中…" : "下载 PDF"}
        </button>
        <button className="ghost-button" onClick={onPrint}>
          打印当前视图
        </button>
        {releasable ? (
          isLocked ? (
            <>
              <button
                className="primary-button"
                onClick={onClone}
                disabled={busy || clonePending}
              >
                {clonePending ? "克隆中…" : "克隆为新版本"}
              </button>
              <span className="ai-meta">
                已锁定：如需调整，请先克隆为新版本
              </span>
            </>
          ) : (
            <>
              <button
                className="ghost-button"
                onClick={onClone}
                disabled={busy || clonePending}
              >
                {clonePending ? "克隆中…" : "克隆为新版本"}
              </button>
              <button
                className="ghost-button"
                onClick={() => {
                  setPublishOpen(false);
                  setRecalcOpen((open) => !open);
                }}
                aria-expanded={recalcOpen}
                disabled={busy}
              >
                调整并重算
              </button>
              <button
                className="primary-button"
                onClick={() => {
                  setRecalcOpen(false);
                  setPublishOpen((open) => !open);
                }}
                aria-expanded={publishOpen}
                disabled={busy}
              >
                发布并锁定
              </button>
            </>
          )
        ) : (
          <span className="ai-meta">
            该报告不是一致可行报告，仅支持查看与 PDF 导出
          </span>
        )}
      </div>

      {!isLocked && releasable && recalcOpen ? (
        <form
          className="canteen-action-panel"
          aria-label="调整并重算"
          onSubmit={submitRecalc}
        >
          <div className="field-head">
            <span className="field-label">调整并重算</span>
            <span className="field-hint">
              至少填写一项；生成新的未锁定版本，父报告不变
            </span>
          </div>
          <div className="canteen-form-grid">
            <label className="canteen-field">
              <span className="field-label">总预算（元）</span>
              <input
                className="text-input"
                inputMode="decimal"
                value={budgetText}
                onChange={(event) => {
                  setBudgetText(event.target.value);
                  setFormError(null);
                }}
                placeholder={`当前 ${currentBudgetLabel(report)}`}
                disabled={busy}
              />
              <span className="field-hint">留空则继承当前预算</span>
            </label>
            <label className="canteen-field">
              <span className="field-label">午餐可用工时（小时）</span>
              <input
                className="text-input"
                inputMode="decimal"
                value={lunchHoursText}
                onChange={(event) => {
                  setLunchHoursText(event.target.value);
                  setFormError(null);
                }}
                placeholder={
                  lunchHours != null ? `当前 ${lunchHours} 小时` : "例如 9"
                }
                disabled={busy}
              />
              <span className="field-hint">0–24，留空则继承当前工时</span>
            </label>
          </div>
          {formError ? (
            <div className="inline-error" role="alert">
              {formError}
            </div>
          ) : null}
          <div className="canteen-form-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={busy || recalcPending}
            >
              {taskRunning
                ? "重算中…"
                : recalcPending
                  ? "提交中…"
                  : "开始重算"}
            </button>
            <button
              type="button"
              className="ghost-button"
              onClick={() => {
                setRecalcOpen(false);
                setFormError(null);
              }}
              disabled={busy}
            >
              取消
            </button>
          </div>
        </form>
      ) : null}

      {!isLocked && releasable && publishOpen ? (
        <form
          className="canteen-action-panel"
          aria-label="发布并锁定"
          onSubmit={submitPublish}
        >
          <div>
            <label className="field-label" htmlFor="canteen-publish-note">
              发布备注（可选）
            </label>
            <p className="field-hint" id="canteen-publish-note-hint">
              最多 200 字；发布即锁定，不可再修改或重算，只能克隆新版本。
            </p>
          </div>
          <input
            id="canteen-publish-note"
            className="text-input"
            value={publishNote}
            maxLength={200}
            onChange={(event) => setPublishNote(event.target.value)}
            placeholder="例如：复核通过，归档 2026-12"
            aria-describedby="canteen-publish-note-hint"
            disabled={busy}
          />
          <div className="canteen-form-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={busy || publishPending}
            >
              {publishPending ? "发布中…" : "确认发布并锁定"}
            </button>
            <button
              type="button"
              className="ghost-button"
              onClick={() => setPublishOpen(false)}
              disabled={publishPending}
            >
              取消
            </button>
          </div>
        </form>
      ) : null}
    </section>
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
    <section className="panel canteen-report-body">
      <div className="stats-row canteen-stats">
        <div className="stat">
          <span>28 天成本</span>
          <strong>{money(summary.total_cost_cents)}</strong>
          <small>
            预算 {money(summary.total_budget_cents)} · 使用率{" "}
            {(summary.budget_utilization * 100).toFixed(1)}%
          </small>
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
            浪费 {grams(summary.waste_g)}（
            {(summary.waste_rate * 100).toFixed(2)}%）
          </small>
        </div>
      </div>

      <div className="chip-row canteen-tabs">
        {(
          [
            ["menu", "28 天菜单"],
            ["comparison", "基线对比"],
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
                      <span className="slot-label">
                        {SLOT_LABEL[dish.slot]}
                      </span>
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

      {section === "comparison" ? (
        <BaselineComparisonPanel report={report} />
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
                <div
                  key={`${c.day}-${c.meal}-${c.nutrient}`}
                  className="issue"
                >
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
            {report.consistency_checks.length} 通过（
            {report.consistent ? "一致" : "不一致"}）；求解耗时 {report.solve_ms}{" "}
            ms，状态 {report.solver_status}。
          </p>
          <div className="constraint-list">
            {report.consistency_checks.map((check) => (
              <div
                key={check.name}
                className={`issue ${check.passed ? "" : "bad"}`}
              >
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

function CostProfileCard({
  title,
  profile,
}: {
  title: string;
  profile: MenuCostProfile;
}) {
  return (
    <article className="comparison-card">
      <span className="field-label">{title}</span>
      <strong>{money(profile.total_cost_cents)}</strong>
      <small>
        预算使用 {formatRatio(profile.budget_utilization)} · 人均日成本{" "}
        {money(profile.per_diner_day_cost_cents)}
      </small>
      <small>
        营养 {profile.nutrition_passed}/{profile.nutrition_checks} · 独立验证{" "}
        {profile.verified ? "通过" : "未通过"} · 违规 {profile.violation_count}
      </small>
      <small>{profileSummary(profile)}</small>
    </article>
  );
}

function BaselineComparisonPanel({ report }: { report: CanteenReport }) {
  const comparison = useQuery({
    queryKey: ["canteen-baseline-comparison", report.id],
    queryFn: () => api.canteenBaselineComparison(report.id),
    retry: false,
    staleTime: 30_000,
  });

  if (comparison.isPending) {
    return (
      <div className="canteen-section" role="status">
        正在加载规则基线对比…
      </div>
    );
  }
  if (comparison.isError) {
    return (
      <div className="canteen-section">
        <div className="inline-error" role="alert">
          {errorMessage(comparison.error)}
        </div>
        <div className="canteen-form-actions">
          <button
            type="button"
            className="ghost-button"
            onClick={() => void comparison.refetch()}
            disabled={comparison.isFetching}
          >
            {comparison.isFetching ? "重试中…" : "重试"}
          </button>
        </div>
      </div>
    );
  }
  const data = comparison.data;
  if (!data) return null;
  const isCostMode = data.candidate.objective_mode === "cost";
  const candidateModeLabel = isCostMode ? "成本目标" : "可行解";
  const fairnessRows = FAIRNESS_ROWS.map(({ key, label }) => ({
    key,
    label,
    passed: data.fairness[key],
  }));
  const fairnessPassed = fairnessRows.filter((row) => row.passed).length;

  return (
    <section
      className="canteen-section baseline-comparison"
      aria-label="规则基线对比"
    >
      <div className="comparison-head">
        <div>
          <h3>规则基线对比</h3>
          <p className="workspace-subtitle">
            基线方法：{data.baseline_method} · 合成 fixture
            7 天循环模板（不调用 CP-SAT、不做成本优化）。
          </p>
        </div>
        <div className="chip-row" style={{ marginTop: 0 }}>
          {data.synthetic ? <span className="chip">合成 fixture</span> : null}
          <span className="chip">候选：{candidateModeLabel}</span>
        </div>
      </div>

      <p
        className={`comparison-mode-note ${isCostMode ? "" : "warn"}`}
        role="note"
      >
        {isCostMode
          ? "候选报告使用 CP-SAT 成本目标；时限内 feasible 解不构成全局最优证明，请结合报告的 solver_status 与口径说明理解结果。"
          : "候选报告为可行解模式（未启用成本目标）；该差异属偶然，不做降本结论。建议生成成本目标报告后再做成本目标对比。"}
      </p>

      <div className="comparison-cards">
        <CostProfileCard
          title={`候选菜单（${candidateModeLabel}）`}
          profile={data.candidate}
        />
        <CostProfileCard
          title={`规则基线（${data.baseline_method}）`}
          profile={data.baseline}
        />
        <article className="comparison-card comparison-delta-card">
          <span className="field-label">
            相对规则基线成本差（基线 − 候选）
          </span>
          <strong>{formatSignedMoney(data.delta_cents)}</strong>
          <small>
            相对基线差额比例 {formatSignedPercent(data.savings_pct)}（正值 =
            候选低于基线）
          </small>
          <small>
            敏感性区间 {formatSignedPercent(data.sensitivity_min_savings_pct)}{" "}
            至 {formatSignedPercent(data.sensitivity_max_savings_pct)}
          </small>
        </article>
      </div>

      <div>
        <div className="comparison-subhead">
          <h4>公平性检查</h4>
          <span className="chip">
            {fairnessPassed}/{FAIRNESS_ROWS.length} 通过
          </span>
        </div>
        <ul className="fairness-grid">
          {fairnessRows.map((row) => (
            <li
              key={row.key}
              className={`fairness-item ${row.passed ? "" : "fail"}`}
            >
              <span className="fairness-mark" aria-hidden="true">
                {row.passed ? "✓" : "✗"}
              </span>
              <span>
                {row.label}：{row.passed ? "通过" : "未通过"}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <div className="comparison-subhead">
          <h4>价格敏感性（固定菜单重算，不重新求解）</h4>
          <span className="chip">
            敏感性区间{" "}
            {formatSignedPercent(data.sensitivity_min_savings_pct)} 至{" "}
            {formatSignedPercent(data.sensitivity_max_savings_pct)}
          </span>
        </div>
        <div className="canteen-table-scroll">
          <table className="canteen-table comparison-table">
            <thead>
              <tr>
                <th scope="col">价格情景</th>
                <th scope="col">候选成本</th>
                <th scope="col">基线成本</th>
                <th scope="col">成本差（基线 − 候选）</th>
                <th scope="col">差额比例</th>
                <th scope="col">营养</th>
              </tr>
            </thead>
            <tbody>
              {data.sensitivity.map((row) => (
                <tr key={row.scenario} title={row.description}>
                  <td>
                    {BASELINE_SCENARIO_LABEL[row.scenario] ?? row.scenario}
                    <small className="comparison-factor">
                      {" "}
                      ×{row.factor.toFixed(2)}
                    </small>
                  </td>
                  <td>{money(row.candidate_cost_cents)}</td>
                  <td>{money(row.baseline_cost_cents)}</td>
                  <td>{formatSignedMoney(row.delta_cents)}</td>
                  <td>{formatSignedPercent(row.savings_pct)}</td>
                  <td>{row.nutrition_unchanged ? "✓ 不变" : "✗ 变化"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <h4>口径与边界</h4>
        <ul className="comparison-caveat-list">
          <li>
            合成 {report.canteen_id} fixture 规则基线实验：7 天循环模板启发式，不是真实食堂、人工菜单或现场实验。
          </li>
          <li>
            营养等价指双方通过同一套每餐营养窗口检查（当前双方{" "}
            {data.candidate.nutrition_passed}/{data.candidate.nutrition_checks}{" "}
            与 {data.baseline.nutrition_passed}/
            {data.baseline.nutrition_checks}），不是营养总量完全相同。
          </li>
          <li>成本为每份配方食材成本 × 人数，不含包装采购取整差异。</li>
          <li>
            敏感性仅对固定菜单按价格冲击重算，不重新求解、不优化、不改变菜品与营养。
          </li>
          <li>
            {isCostMode
              ? "成本目标使用 CP-SAT 时限求解；solver_status=feasible 不证明全局最优，结果可随硬件、线程预算与时限变化。"
              : "可行解模式差异仅作探索，不构成降本结论。"}
          </li>
        </ul>
        <details className="comparison-raw-caveats">
          <summary>接口原始口径（{data.caveats.length} 条）</summary>
          <ul>
            {data.caveats.map((caveat, index) => (
              <li key={index}>{caveat}</li>
            ))}
          </ul>
        </details>
      </div>
    </section>
  );
}

function ConflictBody({ report }: { report: CanteenReport }) {
  const diagnosis = report.conflict_diagnosis;
  return (
    <section className="panel canteen-report-body">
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
                    {CONFLICT_LABEL[String(probe.relax)] ?? String(probe.relax)}{" "}
                    · {String(probe.result)}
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