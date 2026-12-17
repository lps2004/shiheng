import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { triggerDownload } from "../lib/download";
import {
  buildSharedPlanUrl,
  formatDateTime,
  shareStatusLabel,
} from "../lib/share";
import type { ShareLinkSummary } from "../types";

interface Props {
  planId: string;
  householdId: string;
}

interface CreatedShare {
  planId: string;
  link: ShareLinkSummary;
  token: string;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请稍后重试";
}

const shareLinksKey = (planId: string) => ["share-links", planId] as const;

export default function ShareExportPanel({ planId, householdId }: Props) {
  const queryClient = useQueryClient();
  const mountedRef = useRef(true);
  const planIdRef = useRef(planId);
  const householdIdRef = useRef(householdId);
  planIdRef.current = planId;
  householdIdRef.current = householdId;
  const createPendingRef = useRef(false);
  const downloadPendingRef = useRef(false);
  const revokePendingRef = useRef<Set<string>>(new Set());

  const [expiresInDays, setExpiresInDays] = useState("7");
  const [created, setCreated] = useState<CreatedShare | null>(null);
  const [copyMessage, setCopyMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingRevokeIds, setPendingRevokeIds] = useState<Set<string>>(() => new Set());

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    createPendingRef.current = false;
    downloadPendingRef.current = false;
    revokePendingRef.current = new Set();
    setExpiresInDays("7");
    setCreated(null);
    setCopyMessage(null);
    setNotice(null);
    setActionError(null);
    setPendingRevokeIds(new Set());
  }, [planId, householdId]);

  const linksQuery = useQuery({
    queryKey: shareLinksKey(planId),
    queryFn: () => api.planShareLinks(planId),
  });

  const createShare = useMutation({
    mutationFn: (variables: { planId: string; householdId: string; days: number }) =>
      api.createPlanShareLink(variables.planId, variables.days),
    onSuccess: (data, variables) => {
      void queryClient.invalidateQueries({ queryKey: shareLinksKey(variables.planId) });
      if (
        !mountedRef.current ||
        planIdRef.current !== variables.planId ||
        householdIdRef.current !== variables.householdId
      ) {
        return;
      }
      setCreated({ planId: variables.planId, link: data.link, token: data.token });
      setCopyMessage(null);
      setNotice(`分享链接已生成，有效期至 ${formatDateTime(data.link.expires_at)}。`);
      setActionError(null);
    },
    onError: (error, variables) => {
      if (
        !mountedRef.current ||
        planIdRef.current !== variables.planId ||
        householdIdRef.current !== variables.householdId
      ) {
        return;
      }
      setNotice(null);
      setActionError(errorMessage(error));
    },
  });

  const revokeShare = useMutation({
    mutationFn: (variables: {
      planId: string;
      householdId: string;
      shareId: string;
    }) => api.revokeShareLink(variables.householdId, variables.shareId),
    onSuccess: (_summary, variables) => {
      void queryClient.invalidateQueries({ queryKey: shareLinksKey(variables.planId) });
      if (
        !mountedRef.current ||
        planIdRef.current !== variables.planId ||
        householdIdRef.current !== variables.householdId
      ) {
        return;
      }
      setCreated((current) =>
        current && current.link.id === variables.shareId ? null : current,
      );
      setCopyMessage(null);
      setNotice("分享链接已撤销，旧链接不可再访问。");
      setActionError(null);
    },
    onError: (error, variables) => {
      if (
        !mountedRef.current ||
        planIdRef.current !== variables.planId ||
        householdIdRef.current !== variables.householdId
      ) {
        return;
      }
      setNotice(null);
      setActionError(errorMessage(error));
    },
  });

  const downloadPdf = useMutation({
    mutationFn: (targetPlanId: string) => api.downloadPlanPdf(targetPlanId),
    onSuccess: ({ blob, filename }, targetPlanId) => {
      triggerDownload(blob, filename);
      if (!mountedRef.current || planIdRef.current !== targetPlanId) return;
      setNotice("家庭计划 PDF 已开始下载。");
      setActionError(null);
    },
    onError: (error, targetPlanId) => {
      if (!mountedRef.current || planIdRef.current !== targetPlanId) return;
      setNotice(null);
      setActionError(`家庭计划 PDF 下载失败：${errorMessage(error)}`);
    },
  });

  const handleDownload = () => {
    if (downloadPendingRef.current) return;
    downloadPendingRef.current = true;
    setActionError(null);
    downloadPdf.mutate(planId, {
      onSettled: () => {
        downloadPendingRef.current = false;
      },
    });
  };

  const handleCreate = () => {
    if (createPendingRef.current || revokePendingRef.current.size > 0) return;
    const trimmed = expiresInDays.trim();
    const days = Number(trimmed);
    if (!/^\d+$/.test(trimmed) || !Number.isInteger(days) || days < 1 || days > 90) {
      setNotice(null);
      setActionError("有效期请输入 1–90 的整数天数。");
      return;
    }
    createPendingRef.current = true;
    setActionError(null);
    const targetPlanId = planId;
    const targetHouseholdId = householdId;
    createShare.mutate(
      { planId: targetPlanId, householdId: targetHouseholdId, days },
      {
        onSettled: () => {
          if (planIdRef.current !== targetPlanId) return;
          createPendingRef.current = false;
        },
      },
    );
  };

  const handleRevoke = (shareId: string) => {
    if (
      createPendingRef.current ||
      revokePendingRef.current.size > 0 ||
      revokePendingRef.current.has(shareId)
    ) {
      return;
    }
    revokePendingRef.current.add(shareId);
    setPendingRevokeIds(new Set(revokePendingRef.current));
    setActionError(null);
    const targetPlanId = planId;
    const targetHouseholdId = householdId;
    revokeShare.mutate(
      { planId: targetPlanId, householdId: targetHouseholdId, shareId },
      {
        onSettled: () => {
          if (planIdRef.current !== targetPlanId) return;
          revokePendingRef.current.delete(shareId);
          if (mountedRef.current) setPendingRevokeIds(new Set(revokePendingRef.current));
        },
      },
    );
  };

  const activeCreated = created && created.planId === planId ? created : null;
  const shareUrl = activeCreated
    ? buildSharedPlanUrl(window.location.origin, activeCreated.token)
    : null;

  const copyLink = async () => {
    if (!shareUrl) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(shareUrl);
      if (mountedRef.current) setCopyMessage("已复制分享链接。");
    } catch {
      if (mountedRef.current) setCopyMessage("复制失败，请手动选择链接复制。");
    }
  };

  const links = linksQuery.data ?? [];
  const creating = createShare.isPending;
  const downloading = downloadPdf.isPending;
  const revokingAny = pendingRevokeIds.size > 0;

  return (
    <section className="panel family-tool-panel" aria-labelledby="share-export-title">
      <div className="family-tool-head">
        <div>
          <h2 id="share-export-title">导出与只读分享</h2>
          <p className="workspace-subtitle">
            导出 A4 打印版家庭计划 PDF，或生成可随时撤销的只读分享链接；公开页只展示菜单与采购摘要，不含家庭成员、过敏原或预算。
          </p>
        </div>
        <button
          type="button"
          className="primary-button"
          disabled={downloading}
          onClick={handleDownload}
        >
          {downloading ? "PDF 准备中…" : "下载 PDF"}
        </button>
      </div>

      <div className="family-tool-body">
        {notice ? (
          <p className="success-box family-tool-notice" role="status">
            {notice}
          </p>
        ) : null}
        {actionError ? (
          <p className="inline-error family-tool-error" role="alert">
            {actionError}
          </p>
        ) : null}

        <div className="share-create-row">
          <label htmlFor="share-expiry-days">有效期（天）</label>
          <input
            id="share-expiry-days"
            className="share-days-input"
            type="number"
            inputMode="numeric"
            min={1}
            max={90}
            step={1}
            value={expiresInDays}
            onChange={(event) => setExpiresInDays(event.target.value)}
            disabled={creating || revokingAny}
          />
          <button
            type="button"
            className="ghost-button"
            disabled={creating || revokingAny}
            onClick={handleCreate}
          >
            {creating ? "生成中…" : "生成只读分享链接"}
          </button>
          <span className="family-tool-hint">1–90 天，默认 7 天</span>
        </div>

        {activeCreated && shareUrl ? (
          <div className="share-created">
            <div className="share-created-head">
              <strong>新分享链接（仅本次显示）</strong>
              <span className="chip">请立即保存</span>
            </div>
            <p className="workspace-subtitle">
              服务端只保存令牌摘要，离开页面后无法再次查看完整链接；可随时在下方撤销。
            </p>
            <div className="share-copy-row">
              <input
                className="share-url-input"
                readOnly
                aria-label="只读分享链接"
                value={shareUrl}
                onFocus={(event) => event.currentTarget.select()}
              />
              <button type="button" className="primary-button" onClick={() => void copyLink()}>
                复制链接
              </button>
            </div>
            {copyMessage ? (
              <p className="family-tool-empty" role="status">
                {copyMessage}
              </p>
            ) : null}
          </div>
        ) : null}

        <div className="share-history">
          <div className="share-history-head">
            <h3>本计划的分享链接</h3>
            <span className="family-tool-hint">公开页路径：/shared/plans/&lt;令牌&gt;</span>
          </div>

          {linksQuery.isLoading ? (
            <p className="family-tool-empty">载入分享链接…</p>
          ) : linksQuery.error ? (
            <div className="inline-error family-tool-error" role="alert">
              <span>分享链接列表加载失败：{errorMessage(linksQuery.error)}</span>
              <button
                type="button"
                className="ghost-button"
                onClick={() => void linksQuery.refetch()}
              >
                重试
              </button>
            </div>
          ) : links.length === 0 ? (
            <p className="family-tool-empty">尚无分享链接。</p>
          ) : (
            <ul className="share-link-list">
              {links.map((link) => {
                const revoking = pendingRevokeIds.has(link.id);
                return (
                  <li className="share-link-row" key={link.id}>
                    <div>
                      <strong>只读分享链接</strong>
                      <small>
                        创建 {formatDateTime(link.created_at)} · 到期{" "}
                        {formatDateTime(link.expires_at)}
                      </small>
                    </div>
                    <div className="share-link-actions">
                      <span className={`chip share-status ${link.status}`}>
                        {shareStatusLabel(link.status)}
                      </span>
                      {link.status === "active" ? (
                        <button
                          type="button"
                          className="ghost-button danger-choice"
                          aria-label={`撤销分享链接 ${link.id}`}
                          disabled={revoking || creating || revokingAny}
                          onClick={() => handleRevoke(link.id)}
                        >
                          {revoking ? "撤销中…" : "撤销"}
                        </button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}