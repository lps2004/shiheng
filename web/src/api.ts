import type {
  AIRun,
  CanteenBaselineComparison,
  CanteenDetail,
  CanteenObjectiveMode,
  CanteenRecalculationRequest,
  CanteenReport,
  CanteenReportSummary,
  CanteenSummary,
  CanteenTaskView,
  ClarifyPayload,
  CommitResult,
  ConfirmInventoryPhotoRequest,
  ConstraintDraft,
  CritiqueResult,
  ExplanationResult,
  HouseholdDetail,
  HouseholdSummary,
  ImprovementResult,
  IntakeResult,
  InventoryPhotoConfirmResponse,
  InventoryPhotoDraft,
  InventoryPhotoUpload,
  Plan,
  PlanSummary,
  RagAnswer,
  Recipe,
} from "./types";

const API_BASE = "/api/v1";

export interface DownloadedFile {
  blob: Blob;
  filename: string;
}

async function responseError(response: Response): Promise<Error> {
  let message = `请求失败（HTTP ${response.status}）`;
  try {
    const body = (await response.json()) as {
      detail?: string;
      error?: { message?: string };
    };
    if (body.error?.message) message = body.error.message;
    else if (body.detail) message = body.detail;
  } catch {
    // keep the status message
  }
  return new Error(message);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) throw await responseError(response);
  return (await response.json()) as T;
}

async function downloadPdf(path: string, reportId: string): Promise<DownloadedFile> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: "application/pdf" },
  });
  if (!response.ok) throw await responseError(response);
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  return {
    blob,
    filename: match?.[1] ?? `shiheng-canteen-report-${reportId}.pdf`,
  };
}

export const api = {
  households: () => request<HouseholdSummary[]>("/households"),
  household: (id: string) => request<HouseholdDetail>(`/households/${id}`),
  analyzeInventoryPhoto: (householdId: string, payload: InventoryPhotoUpload) =>
    request<InventoryPhotoDraft>(`/households/${householdId}/inventory-photos/analyze`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  inventoryPhotos: (householdId: string) =>
    request<InventoryPhotoDraft[]>(`/households/${householdId}/inventory-photos`),
  inventoryPhoto: (householdId: string, draftId: string) =>
    request<InventoryPhotoDraft>(
      `/households/${householdId}/inventory-photos/${draftId}`,
    ),
  confirmInventoryPhoto: (
    householdId: string,
    draftId: string,
    payload: ConfirmInventoryPhotoRequest,
  ) =>
    request<InventoryPhotoConfirmResponse>(
      `/households/${householdId}/inventory-photos/${draftId}/confirm`,
      { method: "POST", body: JSON.stringify(payload) },
    ),
  discardInventoryPhoto: (householdId: string, draftId: string) =>
    request<InventoryPhotoDraft>(
      `/households/${householdId}/inventory-photos/${draftId}/discard`,
      { method: "POST" },
    ),
  recipes: () => request<Recipe[]>("/recipes"),
  history: (householdId: string) =>
    request<PlanSummary[]>(`/households/${householdId}/plans`),
  plan: (planId: string) => request<{ plan: Plan; verified: true }>(`/plans/${planId}`),
  generate: (householdId: string, timeLimitS = 3) =>
    request<{ plan: Plan; verified: true }>("/plans", {
      method: "POST",
      body: JSON.stringify({ household_id: householdId, time_limit_s: timeLimitS }),
    }),
  critique: (planId: string) =>
    request<CritiqueResult>(`/plans/${planId}/critique`, { method: "POST" }),
  explain: (planId: string) =>
    request<ExplanationResult>(`/plans/${planId}/explanation`, { method: "POST" }),
  improve: (planId: string, timeLimitS = 5) =>
    request<ImprovementResult>(`/plans/${planId}/improve`, {
      method: "POST",
      body: JSON.stringify({ time_limit_s: timeLimitS }),
    }),
  aiRuns: (planId: string) => request<AIRun[]>(`/plans/${planId}/ai-runs`),
  canteens: () => request<CanteenSummary[]>("/canteens"),
  canteen: (id: string) => request<CanteenDetail>(`/canteens/${id}`),
  canteenReports: (canteenId: string) =>
    request<CanteenReportSummary[]>(`/canteens/${canteenId}/reports`),
  startCanteenReport: (
    canteenId: string,
    objective: CanteenObjectiveMode = "feasible",
  ) =>
    request<CanteenTaskView>(
      `/canteens/${canteenId}/reports${objective === "cost" ? "?objective=cost" : ""}`,
      { method: "POST" },
    ),
  canteenTask: (taskId: string) => request<CanteenTaskView>(`/canteen-tasks/${taskId}`),
  cancelCanteenTask: (taskId: string) =>
    request<CanteenTaskView>(`/canteen-tasks/${taskId}/cancel`, { method: "POST" }),
  retryCanteenTask: (taskId: string) =>
    request<CanteenTaskView>(`/canteen-tasks/${taskId}/retry`, { method: "POST" }),
  canteenReport: (reportId: string) =>
    request<CanteenReport>(`/canteen-reports/${reportId}`),
  canteenBaselineComparison: (reportId: string) =>
    request<CanteenBaselineComparison>(
      `/canteen-reports/${reportId}/baseline-comparison`,
    ),
  downloadCanteenReportPdf: (reportId: string) =>
    downloadPdf(`/canteen-reports/${reportId}/export.pdf`, reportId),
  recalculateCanteenReport: (
    reportId: string,
    payload: CanteenRecalculationRequest,
  ) =>
    request<CanteenTaskView>(`/canteen-reports/${reportId}/recalculate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  publishCanteenReport: (reportId: string, note: string) => {
    const trimmed = note.trim();
    return request<CanteenReport>(`/canteen-reports/${reportId}/publish`, {
      method: "POST",
      body: JSON.stringify(trimmed ? { note: trimmed } : {}),
    });
  },
  cloneCanteenReport: (reportId: string) =>
    request<CanteenReport>(`/canteen-reports/${reportId}/clone`, {
      method: "POST",
    }),
  askGuideline: (question: string) =>
    request<RagAnswer>("/rag/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  intakeUnderstand: (householdId: string, text: string) =>
    request<IntakeResult>("/intake/understand", {
      method: "POST",
      body: JSON.stringify({ household_id: householdId, text }),
    }),
  intakeClarify: (payload: ClarifyPayload) =>
    request<IntakeResult>("/intake/clarify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  intakeCommit: (draft: ConstraintDraft) =>
    request<CommitResult>("/intake/commit", {
      method: "POST",
      body: JSON.stringify({ draft }),
    }),
};