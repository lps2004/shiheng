import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { latency, sourceLabel } from "../lib/format";
import type { RagAnswer } from "../types";

const MAX_QUESTION_CHARS = 300;
const SAMPLES = ["食盐每天吃多少合适？", "2026年12月全国猪肉平均批发价是多少？"];
const REFUSAL_LABEL: Record<string, string> = {
  insufficient_evidence: "证据不足",
  citation_check_failed: "引用校验未通过",
};

export default function RagAskPage() {
  const [question, setQuestion] = useState("");
  const [pendingQuestion, setPendingQuestion] = useState("");
  const [answer, setAnswer] = useState<RagAnswer | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const ask = useMutation({
    mutationFn: (value: string) => api.askGuideline(value),
    onMutate: () => {
      setErrorText(null);
      setAnswer(null);
    },
    onSuccess: (data) => {
      setAnswer(data);
    },
    onError: (error: Error) => {
      setErrorText(error.message);
    },
  });

  const trimmed = question.trim();

  const submitQuestion = (value: string) => {
    if (ask.isPending) return;
    const next = value.trim();
    if (!next) return;
    setPendingQuestion(next);
    ask.mutate(next);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (ask.isPending) return;
    submitQuestion(question);
  };

  return (
    <main className="rag-layout">
      <section className="panel">
        <div className="workspace-header">
          <div>
            <h2>指南 · 证据问答</h2>
            <p className="workspace-title">先找证据，再回答</p>
            <p className="workspace-subtitle">
              39 条原创摘要知识卡（非指南原文转载）· bge-m3 向量 + 词法混合检索 · 两轮充分性审查 ·
              确定性引用校验。证据不足会拒答并说明缺口。
            </p>
          </div>
          <div className="chip-row" style={{ marginTop: 0 }}>
            <span className="chip">原创摘要卡</span>
            <span className="chip">pgvector + 词法</span>
            <span className="chip">引用可核验</span>
          </div>
        </div>

        <form className="ask-form" onSubmit={handleSubmit}>
          <div className="field-head">
            <label className="field-label" htmlFor="rag-question">
              描述你想确认的饮食或规划问题
            </label>
            <span className="field-hint">
              {question.length}/{MAX_QUESTION_CHARS}
            </span>
          </div>
          <textarea
            id="rag-question"
            className="ask-input"
            rows={3}
            maxLength={MAX_QUESTION_CHARS}
            placeholder="例如：食盐每天吃多少合适？"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            disabled={ask.isPending}
          />
          <div className="ask-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={ask.isPending || trimmed.length === 0}
            >
              {ask.isPending ? "检索并校验中…" : "提问"}
            </button>
            <div className="sample-row">
              <span className="field-hint">试试这样问</span>
              {SAMPLES.map((sample) => (
                <button
                  key={sample}
                  type="button"
                  className="ghost-button sample-button"
                  onClick={() => setQuestion(sample)}
                  disabled={ask.isPending}
                >
                  {sample}
                </button>
              ))}
            </div>
          </div>
        </form>

        {errorText ? (
          <div className="inline-error" role="alert">
            {errorText}
          </div>
        ) : null}
      </section>

      {ask.isPending ? (
        <section className="panel rag-result" aria-live="polite">
          <div className="empty-state">
            <h3>正在检索与校验</h3>
            <p>
              “{pendingQuestion}” 正在拆解子查询、检索知识卡并审查证据充分性，随后会校验引用。
            </p>
            <div className="skeleton" />
          </div>
        </section>
      ) : answer ? (
        <section className="panel rag-result" aria-live="polite">
          {answer.status === "answered" ? (
            <AnsweredView answer={answer} />
          ) : (
            <RefusedView answer={answer} />
          )}
        </section>
      ) : (
        <section className="panel">
          <div className="empty-state">
            <h3>先问一个知识卡里有答案的问题</h3>
            <p>
              知识卡覆盖营养、过敏原、预算库存、食堂、厨具与规划。品牌、地方政策、统计数据、
              语料外问题与个体医疗建议不在范围内；证据不足时系统会明确拒答，不编造答案。
            </p>
          </div>
        </section>
      )}
    </main>
  );
}

function AnswerMeta({ answer }: { answer: RagAnswer }) {
  const meta = answer.meta;
  return (
    <div className="rag-meta">
      <span className="chip">{answer.retrieval_rounds} 轮检索</span>
      {meta ? (
        <>
          <span className={`source-badge ${meta.source === "fallback" ? "fallback" : ""}`}>
            {sourceLabel(meta.source)}
          </span>
          <span className="ai-meta">
            {meta.model} · {latency(meta.latency_ms)} · run {meta.run_id}
            {meta.fallback_reason ? ` · ${meta.fallback_reason}` : ""}
          </span>
        </>
      ) : (
        <span className="ai-meta">未返回运行元信息</span>
      )}
    </div>
  );
}

function SubQueries({ answer }: { answer: RagAnswer }) {
  if (answer.sub_queries.length === 0) return null;
  return (
    <div className="chip-row">
      <span className="chip">拆解子查询</span>
      {answer.sub_queries.map((sub, index) => (
        <span key={`${sub}-${index}`} className="chip">
          {sub}
        </span>
      ))}
    </div>
  );
}

function AnsweredView({ answer }: { answer: RagAnswer }) {
  const citationNo = new Map(answer.citations.map((citation, index) => [citation.id, index + 1]));
  return (
    <div className="rag-answer">
      <div className="workspace-header">
        <div>
          <h2>回答</h2>
          <p className="workspace-title rag-question">{answer.question}</p>
        </div>
        <AnswerMeta answer={answer} />
      </div>

      <SubQueries answer={answer} />

      <div className="rag-sections">
        {answer.sections.map((section, sectionIndex) => (
          <article key={`${section.title}-${sectionIndex}`} className="rag-section">
            <h3>{section.title}</h3>
            <ul className="claim-list">
              {section.claims.map((claim, claimIndex) => (
                <li key={claimIndex} className="claim">
                  <span>{claim.text}</span>
                  <span className="cite-refs">
                    {claim.citation_ids.map((id) => (
                      <span key={id} className="cite-ref">
                        [{citationNo.get(id) ?? id}]
                      </span>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          </article>
        ))}
      </div>

      {answer.uncertainty.length > 0 ? (
        <div className="rag-uncertainty">
          <h3>不确定性说明</h3>
          <ul>
            {answer.uncertainty.map((item, index) => (
              <li key={`${item}-${index}`}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="citation-block">
        <h3>引用来源（{answer.citations.length}）</h3>
        <div className="citation-grid">
          {answer.citations.map((citation, index) => (
            <article key={citation.id} className="citation-card">
              <header>
                <span className="citation-index">[{index + 1}]</span>
                <strong>{citation.title}</strong>
                <span className="citation-id">{citation.id}</span>
              </header>
              <p className="citation-meta">
                {citation.section} · {citation.source}
              </p>
              <blockquote>{citation.text}</blockquote>
              <a href={citation.source_url} target="_blank" rel="noreferrer">
                查看机构官网 ↗
              </a>
            </article>
          ))}
        </div>
      </div>

      {answer.verification ? (
        <p className="rag-verify">
          确定性引用校验：保留 {answer.verification.kept_claims}/{answer.verification.raw_claims} 条断言，
          有效引用 {answer.verification.valid_citations}/{answer.verification.raw_citations}
          {answer.verification.dropped_claims > 0
            ? `，剔除 ${answer.verification.dropped_claims} 条无支持断言`
            : "，全部通过"}
          {answer.verification.dropped_reasons.length > 0
            ? `（${answer.verification.dropped_reasons.join("；")}）`
            : ""}
        </p>
      ) : null}
    </div>
  );
}

function RefusedView({ answer }: { answer: RagAnswer }) {
  const reason = answer.refusal_reason ?? "insufficient_evidence";
  const label = REFUSAL_LABEL[reason] ?? reason;
  const title =
    reason === "citation_check_failed" ? "回答未通过引用校验，已拒绝展示" : "证据不足，拒绝回答";
  return (
    <div className="rag-answer">
      <div className="workspace-header">
        <div>
          <h2>拒答</h2>
          <p className="workspace-title rag-question">{answer.question}</p>
        </div>
        <AnswerMeta answer={answer} />
      </div>

      <div className="refusal-box" role="status">
        <div className="chip-row">
          <span className="chip warn">已拒答</span>
          <span className="chip warn">{label}</span>
        </div>
        <h3>{title}</h3>
        <p className="refusal-gap">
          <strong>知识缺口：</strong>
          {answer.gap ?? "知识卡中没有可支撑回答的证据"}
        </p>
        <p className="refusal-note">
          系统不会在证据不足时给出未经证实的结论。可以换一种问法，或查阅机构官网的原始资料。
        </p>
        <p className="ai-meta">拒答原因代码：{reason}</p>
      </div>

      <SubQueries answer={answer} />
    </div>
  );
}