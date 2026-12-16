export type AppView = "family" | "intake" | "rag" | "canteen";

export default function TopBar({
  view,
  onViewChange,
}: {
  view: AppView;
  onViewChange: (view: AppView) => void;
}) {
  return (
    <header className="topbar">
      <div className="brand">
        <h1>食衡</h1>
        <span>约束规划 · 独立校验</span>
      </div>
      <nav className="topbar-nav" aria-label="视图切换">
        <button
          className={`nav-tab ${view === "family" ? "active" : ""}`}
          onClick={() => onViewChange("family")}
        >
          家庭 · 一周计划
        </button>
        <button
          className={`nav-tab ${view === "intake" ? "active" : ""}`}
          onClick={() => onViewChange("intake")}
        >
          智能录入
        </button>
        <button
          className={`nav-tab ${view === "rag" ? "active" : ""}`}
          onClick={() => onViewChange("rag")}
        >
          指南 · 问答
        </button>
        <button
          className={`nav-tab ${view === "canteen" ? "active" : ""}`}
          onClick={() => onViewChange("canteen")}
        >
          食堂 · 28 天报告
        </button>
      </nav>
      <div className="topbar-meta">
        <span className="status-dot" aria-hidden="true" />
        <span>CP-SAT 硬约束 · 独立校验器</span>
      </div>
    </header>
  );
}