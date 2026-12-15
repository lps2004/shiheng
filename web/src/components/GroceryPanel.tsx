import type { GroceryList } from "../types";
import { grams, money } from "../lib/format";

export default function GroceryPanel({ grocery }: { grocery: GroceryList | null }) {
  if (!grocery) {
    return (
      <div className="panel" style={{ padding: "1rem" }}>
        <h2>采购清单</h2>
        <p className="workspace-subtitle" style={{ marginTop: "0.55rem" }}>
          该计划没有采购数据。
        </p>
      </div>
    );
  }

  const stockUsed = grocery.items.reduce((sum, item) => sum + item.stock_used_g, 0);
  const purchased = grocery.items.reduce((sum, item) => sum + item.purchase_g, 0);
  const waste = grocery.items.reduce((sum, item) => sum + item.waste_g, 0);

  return (
    <div className="panel" style={{ padding: "1rem" }}>
      <div className="ai-rail-header">
        <h2>采购清单</h2>
        <span className={`source-badge ${grocery.within_budget ? "" : "fallback"}`}>
          {grocery.within_budget ? "预算内" : "超预算"}
        </span>
      </div>
      <p className="workspace-subtitle" style={{ marginTop: "0.4rem" }}>
        库存抵扣 {grams(stockUsed)} · 采购 {grams(purchased)} · 包装余量 {grams(waste)}
      </p>
      <div className="grocery-list">
        {grocery.items.map((item) => (
          <div className="grocery-item" key={item.food_id}>
            <div>
              <strong>{item.name}</strong>
              <small>
                {item.pack_count > 0
                  ? `${item.pack_count} × ${item.pack_size_g}g · 采购 ${grams(item.purchase_g)}`
                  : "库存已覆盖"}
                {item.stock_used_g > 0 ? ` · 用库存 ${grams(item.stock_used_g)}` : ""}
              </small>
            </div>
            <span className="grocery-price">{money(item.cost_cents)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}