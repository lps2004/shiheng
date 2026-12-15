import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  AIRun,
  AIResultMeta,
  CritiqueResult,
  ExplanationResult,
  ImprovementResult,
} from "../types";
import { latency, shortId, sourceLabel } from "../lib/format";

interface Props {
  planId: string | null;
  onImproved: (planId: string) => void;
}

function SourceBadge({ meta }: { meta: AIResultMeta }) {
  return (
    <span className={`source-badge ${meta.source === "fallback" ? "fallback" : ""}`}>
      {sourceLabel(meta.source)} · {latency(meta.latency_ms)}
    </span>
  );
}

function MetaLine({ meta }: { meta: AIResultMeta }) {
  return (
    <div className="ai-meta">
      {meta.model} · run {shortId(meta.run_id)}
      {meta.prompt_tokens != null
        ? ` · ${meta.prompt_tokens}/${meta.completion_tokens ?? 0} tokens`
        : ""}
      {meta.fallback_reason ? ` · ${meta.fallback_reason}` : ""}
    </div>
  );
}

export default function AiRail({ planId, onImproved }: Props) {
  const [critique, setCritique] = useState<CritiqueResult | null>(null);
  const [explanation, setExplanation] = useState<ExplanationResult | null>(null);
  const [improvement, setImprovement] = useState<ImprovementResult | null>(null);
  const [runs, setRuns] = useState<AIRun[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setCritique(null);
    setExplanation(null);
    setError(null);
    setRuns([]);
  }, [planId]);

  const critiqueMutation = useMutation({
    mutationFn: (id: string) => api.critique(id),
    onSuccess: (data) => {
      setCritique(data);
      setError(null);
    },
    onError: (err: Error) => setError(err.message),
  });

  const explainMutation = useMutation({
    mutationFn: (id: string) => api.explain(id),
    onSuccess: (data) => {
      setExplanation(data);
      setError(null);
    },
    onError: (err: Error) => setError(err.message),
  });

  const improveMutation = useMutation({
    mutationFn: async (id: string) => {
      // Warm the critique cache only when this plan has no fresh critique yet.
      if (!critique) {
        const current = await api.critique(id);
        setCritique(current);
      }
      return api.improve(id);
    },
    onSuccess: (data) => {
      setImprovement(data);
      setError(null);
      if (data.applied && data.new_plan_id) {
        onImproved(data.new_plan_id);
      }
    },
    onError: (err: Error) => setError(err.message),
  });

  const runsMutation = useMutation({
    mutationFn: (id: string) => api.aiRuns(id),
    onSuccess: (data) => setRuns(data),
    onError: (err: Error) => setError(err.message),
  });

  const pending =
    critiqueMutation.isPending ||
    explainMutation.isPending ||
    improveMutation.isPending ||
    runsMutation.isPending;

  if (!planId) {
    return (
      <aside className="panel ai-rail">
        <div className="ai-rail-header">
          <h2>AI 评审台</h2>
        </div>
        <div className="empty-state" style={{ padding: "1.5rem 0.4rem" }}>
          <p>先生成一份计划，再让模型评审、解释或提出改进。</p>
        </div>
      </aside>
    );
  }

  return (
    <aside className="panel ai-rail">
      <div className="ai-rail-header">
        <h2>AI 评审台</h2>
        {critique ? <SourceBadge meta={critique.meta} /> : null}
      </div>
      <p className="workspace-subtitle">
        LLM 只提议与解释；硬约束由 CP-SAT 重算，独立校验器放行。
      </p>

      <div className="ai-actions">
        <button
          className="ai-button"
          disabled={pending}
          onClick={() => critiqueMutation.mutate(planId)}
        >
          评审
        </button>
        <button
          className="ai-button"
          disabled={pending}
          onClick={() => explainMutation.mutate(planId)}
        >
          解释
        </button>
        <button
          className="ai-button"
          disabled={pending}
          onClick={() => improveMutation.mutate(planId)}
        >
          改进
        </button>
      </div>

      {error ? <div className="inline-error">{error}</div> : null}

      {critique ? (
        <section className="ai-block">
          <div className="ai-rail-header">
            <h3>评审意见</h3>
            <span className="source-badge">confidence {critique.critique.confidence.toFixed(2)}</span>
          </div>
          <p>{critique.critique.summary}</p>
          {critique.critique.issues.map((issue, index) => (
            <div className="issue" key={`${issue.code}-${index}`}>
              <strong>
                {issue.severity.toUpperCase()} · {issue.code}
                {issue.day ? ` · 第 ${issue.day} 天` : ""}
              </strong>
              <p>{issue.message}</p>
              <p className="suggestion">建议：{issue.suggestion}</p>
            </div>
          ))}
          <MetaLine meta={critique.meta} />
        </section>
      ) : null}

      {explanation ? (
        <section className="ai-block">
          <div className="ai-rail-header">
            <h3>计划解释</h3>
            <SourceBadge meta={explanation.meta} />
          </div>
          <p>{explanation.text}</p>
          <MetaLine meta={explanation.meta} />
        </section>
      ) : null}

      {improvement ? (
        <section className="ai-block">
          <div className="ai-rail-header">
            <h3>改进结果</h3>
            <SourceBadge meta={improvement.meta} />
          </div>
          <p>{improvement.reason}</p>
          <div className="chip-row">
            <span className="chip">
              {improvement.applied ? "已生成新版本" : "保留原计划"}
            </span>
            {improvement.changed_items > 0 ? (
              <span className="chip">改动 {improvement.changed_items} 项</span>
            ) : null}
            {improvement.frozen_days.length > 0 ? (
              <span className="chip">冻结第 {improvement.frozen_days.join("、")} 天</span>
            ) : null}
          </div>
          {improvement.new_plan_id ? (
            <p className="ai-meta">新计划：{shortId(improvement.new_plan_id)}</p>
          ) : null}
          <MetaLine meta={improvement.meta} />
        </section>
      ) : null}

      <section className="ai-block">
        <div className="ai-rail-header">
          <h3>运行轨迹</h3>
          <button
            className="ghost-button"
            style={{ padding: "0.3rem 0.55rem", fontSize: "0.7rem" }}
            disabled={pending}
            onClick={() => runsMutation.mutate(planId)}
          >
            刷新
          </button>
        </div>
        {runs.length === 0 ? (
          <p className="workspace-subtitle">尚无记录。每次调用都会写入 ai_runs。</p>
        ) : (
          <div className="history-list" style={{ maxHeight: "11rem" }}>
            {runs.slice(0, 6).map((run) => (
              <div className="history-item" key={run.id}>
                <span>
                  {run.kind} · {sourceLabel(run.source)}
                </span>
                <small>
                  {run.latency_ms} ms · {run.prompt_version}
                </small>
              </div>
            ))}
          </div>
        )}
      </section>
    </aside>
  );
}