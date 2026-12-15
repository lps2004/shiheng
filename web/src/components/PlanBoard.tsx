import type { Plan, Recipe } from "../types";
import {
  MEALS,
  MEAL_LABELS,
  SLOTS,
  SLOT_LABELS,
  buildPlanGrid,
  cellKey,
} from "../lib/plan";

interface Props {
  plan: Plan;
  recipes: Recipe[];
}

export default function PlanBoard({ plan, recipes }: Props) {
  const grid = buildPlanGrid(plan, recipes);

  return (
    <section className="plan-board" aria-label="七天膳食计划">
      {plan.days.map((day) => (
        <article className="day-card" key={day.day}>
          <header>
            <strong>第 {day.day} 天</strong>
            <small>{day.items.length} 餐位</small>
          </header>
          {MEALS.map((meal) => (
            <div className="meal-block" key={meal}>
              <div className="meal-label">{MEAL_LABELS[meal]}</div>
              {SLOTS.map((slot) => {
                const cell = grid[cellKey(day.day, meal, slot)];
                return (
                  <div className="slot-row" key={slot}>
                    <span className="slot-label">{SLOT_LABELS[slot]}</span>
                    <span className={`slot-name ${cell ? "" : "empty-cell"}`}>
                      {cell?.recipeName ?? "—"}
                    </span>
                  </div>
                );
              })}
            </div>
          ))}
        </article>
      ))}
    </section>
  );
}