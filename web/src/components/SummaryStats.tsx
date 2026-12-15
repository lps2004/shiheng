import type { Plan } from "../types";
import { money } from "../lib/format";
import { totalSlots, uniqueRecipeCount } from "../lib/plan";

export default function SummaryStats({ plan }: { plan: Plan }) {
  const budget = plan.grocery?.budget_cents ?? 0;
  return (
    <div className="stats-row">
      <div className="stat">
        <span>采购增量</span>
        <strong>{money(plan.total_cost_cents)}</strong>
      </div>
      <div className="stat">
        <span>预算占用</span>
        <strong>{budget ? `${Math.round((plan.total_cost_cents / budget) * 100)}%` : "—"}</strong>
      </div>
      <div className="stat">
        <span>求解耗时</span>
        <strong>{plan.solve_ms} ms</strong>
      </div>
      <div className="stat">
        <span>菜谱 / 餐位</span>
        <strong>
          {uniqueRecipeCount(plan)} / {totalSlots(plan)}
        </strong>
      </div>
    </div>
  );
}