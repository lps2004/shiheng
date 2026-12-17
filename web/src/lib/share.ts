import type { FeedbackSignal, ShareStatus } from "../types";

export const FEEDBACK_SIGNAL_LABELS: Record<FeedbackSignal, string> = {
  like: "喜欢",
  dislike: "不喜欢",
  too_troublesome: "太麻烦",
};

export const SHARE_STATUS_LABELS: Record<ShareStatus, string> = {
  active: "有效",
  expired: "已过期",
  revoked: "已撤销",
};

export function feedbackSignalLabel(signal: FeedbackSignal): string {
  return FEEDBACK_SIGNAL_LABELS[signal];
}

export function shareStatusLabel(status: ShareStatus): string {
  return SHARE_STATUS_LABELS[status];
}

export function sharedTokenFromPath(pathname: string): string | null {
  const match = /^\/shared\/plans\/([^/]+)\/?$/.exec(pathname);
  if (!match) return null;
  try {
    const token = decodeURIComponent(match[1]);
    return token.length > 0 ? token : null;
  } catch {
    return null;
  }
}

export function buildSharedPlanUrl(origin: string, token: string): string {
  return `${origin.replace(/\/+$/, "")}/shared/plans/${encodeURIComponent(token)}`;
}

export function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}