import type { HouseholdDetail, HouseholdSummary, PlanSummary } from "../types";
import { money, shortId } from "../lib/format";

interface Props {
  households: HouseholdSummary[];
  selectedId: string;
  household: HouseholdDetail | undefined;
  history: PlanSummary[];
  activePlanId: string | null;
  generating: boolean;
  onSelectHousehold: (id: string) => void;
  onSelectPlan: (id: string) => void;
  onGenerate: () => void;
}

export default function HouseholdSidebar({
  households,
  selectedId,
  household,
  history,
  activePlanId,
  generating,
  onSelectHousehold,
  onSelectPlan,
  onGenerate,
}: Props) {
  const allergies = new Set(
    (household?.members ?? []).flatMap((member) => member.allergies ?? []),
  );

  return (
    <aside className="panel sidebar">
      <h2>家庭档案</h2>
      <div className="household-list">
        {households.map((item) => (
          <button
            key={item.id}
            className={`household-button ${item.id === selectedId ? "active" : ""}`}
            onClick={() => onSelectHousehold(item.id)}
          >
            <strong>{item.name}</strong>
            <small>
              {item.members} 人 · 周预算 {money(item.weekly_budget_cny * 100)}
            </small>
          </button>
        ))}
      </div>

      <div className="sidebar-section">
        <h2>约束锚点</h2>
        <div className="chip-row">
          <span className="chip">{household?.members.length ?? "—"} 位成员</span>
          <span className="chip">
            预算 {household ? money(household.weekly_budget_cny * 100) : "—"}
          </span>
          <span className="chip">最长 {household?.max_cook_minutes ?? "—"} 分钟</span>
          {[...allergies].map((allergy) => (
            <span key={allergy} className="chip warn">
              过敏原 · {allergy}
            </span>
          ))}
          {(household?.equipment ?? []).map((equipment) => (
            <span key={equipment} className="chip">
              {equipment}
            </span>
          ))}
        </div>
        <button
          className="primary-button"
          style={{ width: "100%", marginTop: "0.85rem" }}
          onClick={onGenerate}
          disabled={generating || !household}
        >
          {generating ? "求解中…" : "生成本周计划"}
        </button>
      </div>

      <div className="sidebar-section">
        <h2>版本历史</h2>
        {history.length === 0 ? (
          <p className="workspace-subtitle" style={{ marginTop: "0.55rem" }}>
            还没有计划。生成后，每次改进都会留下版本。
          </p>
        ) : (
          <div className="history-list">
            {history.map((plan) => (
              <button
                key={plan.id}
                className={`history-item ${plan.id === activePlanId ? "active" : ""}`}
                onClick={() => onSelectPlan(plan.id)}
              >
                <span>
                  v{plan.version} · {shortId(plan.id)}
                </span>
                <small>{money(plan.total_cost_cny * 100)}</small>
              </button>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}