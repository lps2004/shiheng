export default function TopBar() {
  return (
    <header className="topbar">
      <div className="brand">
        <h1>食衡</h1>
        <span>家庭膳食约束规划</span>
      </div>
      <div className="topbar-meta">
        <span className="status-dot" aria-hidden="true" />
        <span>CP-SAT 硬约束 · 独立校验器</span>
      </div>
    </header>
  );
}