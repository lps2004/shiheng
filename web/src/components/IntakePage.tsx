import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { latency, money, sourceLabel } from "../lib/format";
import type {
  AllergenCode,
  ClarifyPayload,
  CommitResult,
  ConstraintDraft,
  DietPatternCode,
  EquipmentCode,
  HouseholdSummary,
  IntakeResult,
} from "../types";

const MAX_TEXT_CHARS = 2000;
const ALLERGEN_LABEL: Record<AllergenCode, string> = {
  egg: "鸡蛋",
  fish: "鱼",
  gluten: "小麦麸质",
  milk: "牛奶",
  shrimp: "虾",
  soy: "大豆",
};
const DIET_LABEL: Record<DietPatternCode, string> = {
  omnivore: "杂食",
  pescatarian: "可吃鱼虾",
  vegetarian: "蛋奶素",
  vegan: "纯素",
};
const EQUIPMENT_LABEL: Record<EquipmentCode, string> = {
  pot: "汤锅",
  rice_cooker: "电饭煲",
  wok: "炒锅",
  oven: "烤箱",
};
const MISSING_LABEL: Record<string, string> = {
  diet_pattern: "饮食模式",
  equipment: "厨具",
  weekly_budget_cny: "周预算",
  max_cook_minutes: "最长做饭时间",
  allergies: "过敏原",
  preferences: "偏好",
};
const IMPACT_LABEL: Record<string, string> = { high: "影响高", medium: "影响中", low: "影响低" };

interface Props {
  households: HouseholdSummary[];
  defaultHouseholdId: string;
  onUseHousehold: (householdId: string) => void;
}

export default function IntakePage({ households, defaultHouseholdId, onUseHousehold }: Props) {
  const queryClient = useQueryClient();
  const [baseId, setBaseId] = useState(defaultHouseholdId);
  const [text, setText] = useState("");
  const [result, setResult] = useState<IntakeResult | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [committed, setCommitted] = useState<CommitResult | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const draftHouseholdId = result?.draft.household_id ?? baseId;
  const householdDetail = useQuery({
    queryKey: ["household", draftHouseholdId],
    queryFn: () => api.household(draftHouseholdId),
    enabled: Boolean(draftHouseholdId),
  });

  const understand = useMutation({
    mutationFn: (input: { householdId: string; text: string }) =>
      api.intakeUnderstand(input.householdId, input.text),
    onMutate: () => {
      setErrorText(null);
      setResult(null);
      setCommitted(null);
      setAnswers({});
    },
    onSuccess: (data) => {
      setResult(data);
    },
    onError: (error) => {
      setErrorText(error instanceof Error ? error.message : "请求失败");
    },
  });

  const clarify = useMutation({
    mutationFn: (payload: ClarifyPayload) => api.intakeClarify(payload),
    onMutate: () => {
      setErrorText(null);
    },
    onSuccess: (data) => {
      setResult(data);
      setAnswers({});
    },
    onError: (error) => {
      setErrorText(error instanceof Error ? error.message : "请求失败");
    },
  });

  const commit = useMutation({
    mutationFn: (draft: ConstraintDraft) => api.intakeCommit(draft),
    onMutate: () => {
      setErrorText(null);
    },
    onSuccess: (data) => {
      setCommitted(data);
      void queryClient.invalidateQueries({ queryKey: ["households"] });
    },
    onError: (error) => {
      setErrorText(error instanceof Error ? error.message : "请求失败");
    },
  });

  const pending = understand.isPending || clarify.isPending || commit.isPending;

  const memberName = (memberId: string | null): string => {
    if (!memberId) return "未指定成员";
    const found = householdDetail.data?.members.find((member) => member.id === memberId);
    return found ? `${found.name}（${memberId}）` : memberId;
  };

  const resetSession = () => {
    if (pending) return;
    setResult(null);
    setCommitted(null);
    setAnswers({});
    setErrorText(null);
  };

  const handleUnderstand = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending) return;
    const value = text.trim();
    if (!value || !baseId) return;
    understand.mutate({ householdId: baseId, text: value });
  };

  const handleBaseChange = (next: string) => {
    if (pending) return;
    setBaseId(next);
    setResult(null);
    setCommitted(null);
    setAnswers({});
    setErrorText(null);
  };

  const questions = result?.status === "needs_clarification" ? result.questions : [];
  const allAnswered =
    questions.length > 0 && questions.every((q) => (answers[q.question_id] ?? "").trim().length > 0);

  const handleClarify = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending || !result || result.status !== "needs_clarification" || !allAnswered) return;
    clarify.mutate({
      household_id: result.draft.household_id,
      draft: result.draft,
      questions: result.questions,
      answers: result.questions.map((q) => ({
        question_id: q.question_id,
        answer: (answers[q.question_id] ?? "").trim(),
      })),
      round: result.round,
      guardrail_flags: result.guardrail_flags,
      meta: result.meta,
    });
  };

  const setAnswer = (questionId: string, value: string) => {
    setAnswers((prev) => ({ ...prev, [questionId]: value }));
  };

  return (
    <main className="intake-layout">
      <section className="panel">
        <div className="workspace-header">
          <div>
            <h2>智能录入 · 约束理解</h2>
            <p className="workspace-title">用一句话说清家里的约束</p>
            <p className="workspace-subtitle">
              自然语言只提议约束草稿：系统做词法落地校验、预算折算和最多 2 轮澄清，确认后创建派生家庭，
              再由 CP-SAT + 独立 Verifier 生成计划。
            </p>
          </div>
          <div className="chip-row" style={{ marginTop: 0 }}>
            <span className="chip">最多 2 轮澄清</span>
            <span className="chip">不生成营养数字</span>
            <span className="chip">Guardrails 输入检查</span>
          </div>
        </div>

        <form className="intake-form" onSubmit={handleUnderstand}>
          <div className="intake-base-row">
            <label className="field-label" htmlFor="intake-household">
              基于现有家庭
            </label>
            <select
              id="intake-household"
              className="select-input"
              value={baseId}
              onChange={(event) => handleBaseChange(event.target.value)}
              disabled={pending}
            >
              {households.map((household) => (
                <option key={household.id} value={household.id}>
                  {household.name}（{household.members} 人 · 周预算{" "}
                  {money(household.weekly_budget_cny * 100)}）
                </option>
              ))}
            </select>
          </div>

          <div className="field-head">
            <label className="field-label" htmlFor="intake-text">
              描述饮食约束
            </label>
            <span className="field-hint">
              {text.length}/{MAX_TEXT_CHARS}
            </span>
          </div>
          <textarea
            id="intake-text"
            className="ask-input"
            rows={3}
            maxLength={MAX_TEXT_CHARS}
            placeholder="例如：家里4口人，月预算3000元，儿子对鸡蛋过敏，不吃辣，有烤箱，做饭30分钟以内"
            value={text}
            onChange={(event) => setText(event.target.value)}
            disabled={pending}
          />

          <div className="ask-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={pending || text.trim().length === 0}
            >
              {understand.isPending ? "正在理解约束…" : "开始理解"}
            </button>
            {result || committed ? (
              <button
                type="button"
                className="ghost-button"
                onClick={resetSession}
                disabled={pending}
              >
                重新描述
              </button>
            ) : null}
            <span className="field-hint">
              {pending ? "正在调用本地模型并校验输出，请稍候…" : "不会保存原文；点“确认并创建新家庭”才会落库"}
            </span>
          </div>
        </form>

        {errorText ? (
          <div className="inline-error" role="alert">
            {errorText}
          </div>
        ) : null}
      </section>

      {committed ? (
        <CommitPanel committed={committed} onUseHousehold={onUseHousehold} />
      ) : result ? (
        result.status === "needs_clarification" ? (
          <ClarifyPanel
            result={result}
            answers={answers}
            allAnswered={allAnswered}
            pending={clarify.isPending}
            onAnswer={setAnswer}
            onSubmit={handleClarify}
          />
        ) : result.status === "ready" ? (
          <DraftPanel
            result={result}
            memberName={memberName}
            pending={commit.isPending}
            onCommit={() => {
              if (pending) return;
              commit.mutate(result.draft);
            }}
          />
        ) : (
          <NeedsFormPanel result={result} />
        )
      ) : (
        <section className="panel">
          <div className="empty-state">
            <h3>把“家里的要求”说成约束草稿</h3>
            <p>
              先选一个现有家庭作为底稿，再描述饮食约束。系统会先过输入 Guardrails，再由本地模型抽取草稿并做规则校验；
              信息不够时会用最多两轮选择题追问，确认草稿后创建派生家庭。
            </p>
          </div>
        </section>
      )}
    </main>
  );
}

function RunMeta({ meta }: { meta: IntakeResult["meta"] }) {
  if (!meta) return <span className="ai-meta">未返回运行元信息</span>;
  return (
    <>
      <span className={`source-badge ${meta.source === "fallback" ? "fallback" : ""}`}>
        {sourceLabel(meta.source)}
      </span>
      <span className="ai-meta">
        {meta.model} · {latency(meta.latency_ms)}
        {meta.fallback_reason ? ` · ${meta.fallback_reason}` : ""}
      </span>
    </>
  );
}

function DraftItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="draft-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function ClarifyPanel({
  result,
  answers,
  allAnswered,
  pending,
  onAnswer,
  onSubmit,
}: {
  result: IntakeResult;
  answers: Record<string, string>;
  allAnswered: boolean;
  pending: boolean;
  onAnswer: (questionId: string, value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const answeredCount = result.questions.filter(
    (q) => (answers[q.question_id] ?? "").trim().length > 0,
  ).length;
  return (
    <section className="panel" aria-live="polite">
      <div className="workspace-header">
        <div>
          <h2>第 {result.round} 轮澄清</h2>
          <p className="workspace-title">再确认 {result.questions.length} 件事</p>
          <p className="workspace-subtitle">
            已确认 {answeredCount}/{result.questions.length} 项 · 最多 2 轮澄清，回答只用于补全约束草稿。
          </p>
        </div>
        <div className="rag-meta">
          <RunMeta meta={result.meta} />
        </div>
      </div>

      <form className="clarify-form" onSubmit={onSubmit}>
        {result.questions.map((question) => {
          const current = answers[question.question_id] ?? "";
          return (
            <fieldset key={question.question_id} className="question-card">
              <legend>{question.question}</legend>
              <div className="question-meta">
                <span className={`chip ${question.impact === "high" ? "warn" : ""}`}>
                  {IMPACT_LABEL[question.impact] ?? question.impact}
                </span>
                <span className="chip">{question.field}</span>
              </div>
              <div className="option-row">
                {question.options.map((option) => {
                  const selected = current === option;
                  return (
                    <button
                      key={option}
                      type="button"
                      className={`option-button ${selected ? "selected" : ""}`}
                      aria-pressed={selected}
                      onClick={() => onAnswer(question.question_id, option)}
                      disabled={pending}
                    >
                      {option}
                    </button>
                  );
                })}
              </div>
              <input
                className="text-input"
                aria-label={`自定义回答：${question.question}`}
                placeholder="或输入自定义回答"
                value={current}
                onChange={(event) => onAnswer(question.question_id, event.target.value)}
                disabled={pending}
              />
            </fieldset>
          );
        })}

        <div className="ask-actions">
          <button
            type="submit"
            className="primary-button"
            disabled={pending || !allAnswered}
          >
            {pending ? "正在更新约束…" : "提交澄清回答"}
          </button>
          {!allAnswered ? (
            <span className="field-hint">每个问题都需要选择或填写一个回答</span>
          ) : null}
        </div>
      </form>
    </section>
  );
}

function DraftPanel({
  result,
  memberName,
  pending,
  onCommit,
}: {
  result: IntakeResult;
  memberName: (memberId: string | null) => string;
  pending: boolean;
  onCommit: () => void;
}) {
  const draft = result.draft;
  const allergyText =
    draft.allergies.length > 0
      ? draft.allergies
          .map((finding) => `${memberName(finding.member_id)} · ${ALLERGEN_LABEL[finding.allergen]}`)
          .join("、")
      : "未提及（沿用原家庭）";
  const equipmentText =
    draft.equipment && draft.equipment.length > 0
      ? draft.equipment.map((item) => EQUIPMENT_LABEL[item]).join("、")
      : "未提及（沿用原家庭）";
  return (
    <section className="panel" aria-live="polite">
      <div className="workspace-header">
        <div>
          <h2>约束草稿</h2>
          <p className="workspace-title">确认后创建派生家庭</p>
          <p className="workspace-subtitle">
            家庭 {draft.household_id} · 第 {result.round} 轮完成 · 只提议约束，不生成营养数字或菜谱。
          </p>
        </div>
        <div className="rag-meta">
          <RunMeta meta={result.meta} />
        </div>
      </div>

      <div className="draft-grid">
        <DraftItem label="过敏原" value={allergyText} />
        <DraftItem
          label="周预算"
          value={
            draft.weekly_budget_cny != null
              ? `${money(Math.round(draft.weekly_budget_cny * 100))}/周`
              : "未提及（沿用原家庭）"
          }
        />
        <DraftItem
          label="饮食模式"
          value={
            draft.diet_pattern ? DIET_LABEL[draft.diet_pattern] : "未提及（沿用原家庭）"
          }
        />
        <DraftItem label="厨具" value={equipmentText} />
        <DraftItem
          label="最长做饭时间"
          value={
            draft.max_cook_minutes != null
              ? `${draft.max_cook_minutes} 分钟`
              : "未提及（沿用原家庭）"
          }
        />
        <DraftItem
          label="偏好"
          value={draft.preferences.length > 0 ? draft.preferences.join("、") : "无"}
        />
        <DraftItem
          label="草稿来源"
          value={draft.source === "llm" ? "LLM 提议 + 规则落地校验" : "规则兜底"}
        />
      </div>

      {draft.unknown_allergens.length > 0 || draft.missing_fields.length > 0 ? (
        <div className="chip-row">
          {draft.unknown_allergens.map((term) => (
            <span key={term} className="chip warn">
              未知过敏原 · {term}
            </span>
          ))}
          {draft.missing_fields.map((field) => (
            <span key={field} className="chip warn">
              待补充 · {MISSING_LABEL[field] ?? field}
            </span>
          ))}
        </div>
      ) : null}

      <div className="ask-actions">
        <button
          type="button"
          className="primary-button"
          onClick={onCommit}
          disabled={pending}
        >
          {pending ? "正在保存…" : "确认并创建新家庭"}
        </button>
        <span className="field-hint">确认后会生成 hx-* 新家庭，可继续用它生成一周计划</span>
      </div>
    </section>
  );
}

function NeedsFormPanel({ result }: { result: IntakeResult }) {
  return (
    <section className="panel" aria-live="polite">
      <div className="workspace-header">
        <div>
          <h2>需要表单或更明确的描述</h2>
          <p className="workspace-title">暂时无法生成可靠草稿</p>
          <p className="workspace-subtitle">
            不返回猜测的约束草稿；请按“谁过敏 + 周/月预算 + 厨具 + 做饭时间 + 饮食偏好”的顺序重新描述。
          </p>
        </div>
        <div className="rag-meta">
          <RunMeta meta={result.meta} />
        </div>
      </div>
      <div className="refusal-box" role="status">
        <div className="chip-row">
          <span className="chip warn">needs_form</span>
          <span className="chip warn">规则兜底</span>
        </div>
        <h3>信息不足或模型输出未通过校验</h3>
        <p className="refusal-note">
          系统已拦截无效的模型输出，没有保存任何草稿或新建家庭。请补充描述后再次点击“开始理解”。
        </p>
      </div>
    </section>
  );
}

function CommitPanel({
  committed,
  onUseHousehold,
}: {
  committed: CommitResult;
  onUseHousehold: (householdId: string) => void;
}) {
  const allergyText =
    Object.entries(committed.allergies).length > 0
      ? Object.entries(committed.allergies)
          .map(
            ([memberId, codes]) =>
              `${memberId}：${codes
                .map((code) => ALLERGEN_LABEL[code as AllergenCode] ?? code)
                .join("、")}`,
          )
          .join("；")
      : "无";
  const equipmentText =
    committed.equipment.length > 0
      ? committed.equipment
          .map((item) => EQUIPMENT_LABEL[item as EquipmentCode] ?? item)
          .join("、")
      : "沿用原家庭";
  return (
    <section className="panel" aria-live="polite">
      <div className="workspace-header">
        <div>
          <h2>已创建派生家庭</h2>
          <p className="workspace-title">{committed.name}</p>
          <p className="workspace-subtitle">
            家庭编号 {committed.household_id} · 基于 {committed.base_household_id}，已写入家庭列表。
          </p>
        </div>
        <div className="chip-row" style={{ marginTop: 0 }}>
          <span className="chip">已持久化</span>
          <span className="chip">{committed.members} 位成员</span>
        </div>
      </div>
      <div className="success-box">
        <div className="draft-grid">
          <DraftItem
            label="周预算"
            value={`${money(Math.round(committed.weekly_budget_cny * 100))}/周`}
          />
          <DraftItem label="最长做饭时间" value={`${committed.max_cook_minutes} 分钟`} />
          <DraftItem label="厨具" value={equipmentText} />
          <DraftItem label="过敏原" value={allergyText} />
        </div>
        <div className="ask-actions">
          <button
            type="button"
            className="primary-button"
            onClick={() => onUseHousehold(committed.household_id)}
          >
            去生成一周计划
          </button>
          <span className="field-hint">切换到家庭视图并选中新家庭</span>
        </div>
      </div>
    </section>
  );
}