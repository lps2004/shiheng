# 食衡 · shiheng（G1 确定性内核）

约束驱动膳食规划系统的 G1 代码仓库：**先把硬约束、营养计算、验证器做对，再接 LLM。**

当前状态：**G1 已跑通 3 个家庭 × 1 天计划；LLM、前端、B 食堂 28 天报告均未开始。**
代码状态：`main` 分支，首个提交 `3ca9c66`。

---

## 1. 当前能做什么

- 加载 25 个食物、8 个菜谱、3 个家庭、25 条价格。
- 按过敏原、饮食模式、厨具、时间、库存做候选过滤。
- 用 OR-Tools CP-SAT 生成 1 天计划（早餐/午餐/晚餐 × 主菜/配菜/主食）。
- 硬约束：预算、库存、每位成员的营养窗口、过敏原、份量、多样性。
- 独立 Verifier 复算过敏原/营养/预算/库存/成本/份量。
- 20 个种子错误全部被 Verifier 捕获。
- `eval-smoke` 输出 3 个家庭的 CSV/JSON。

## 2. 快速开始（Windows PowerShell）

```powershell
cd C:\Users\lps\Desktop\项目\食衡\shiheng

# 已创建 .venv（Python 3.13.16）
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 测试
.\.venv\Scripts\python.exe -m pytest -q

# 覆盖率
.\.venv\Scripts\python.exe -m pytest -q --cov=shiheng --cov-report=term-missing

# 静态检查
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src

# 一键 smoke
.\.venv\Scripts\python.exe -m shiheng.evaluation.smoke
```

> 不要用当前 shell 里的 `python` 别名；用 `py -3.13` 或 `.venv\Scripts\python.exe`。

## 3. 当前实测结果

| 家庭 | 状态 | 通过 | 成本 | 求解耗时 |
|---|---|---|---:|---:|
| h1 两口之家 | optimal | ✅ | ¥38.64 | 12 ms |
| h2 四口之家 | optimal | ✅ | ¥57.36 | 24 ms |
| h3 六口之家（牛奶/虾过敏） | optimal | ✅ | ¥88.02 | 20 ms |

- 测试：18 passed。
- 覆盖率：总 86%；nutrition 100%、verifier 93%、candidates 92%。
- Ruff：all checks passed。
- mypy：19 source files，no issues。
- 20 个种子错误全部捕获。
- 数据：`data/fixtures/manifest.json`（synthetic，status=draft）。

> 这些是 G1 fixture 结果，不是简历数字。P95/成本/准确率要等 G6 的 200 家庭评测。

## 4. 目录

```text
shiheng/
  src/shiheng/
    shared/        # ID、错误、单位、金额
    catalog/       # 食物/菜谱/价格/家庭模型 + fixture 加载
    nutrition/     # 营养计算 + 每人目标 + 份量系数
    planning/      # 候选过滤 + CP-SAT 1 天计划
    verifier/      # 独立校验 + 20 个种子错误
    evaluation/    # smoke 评测
  data/fixtures/   # 25 食物/8 菜谱/3 家庭/25 价格 + manifest
  tests/           # 18 个测试
  eval/reports/    # smoke CSV/JSON
```

## 5. 关键约束

- CP-SAT 是硬约束的唯一裁决者；LLM 还没接入，也不允许产营养数字。
- 计划必须通过独立 `verifier` 才能返回。
- G1 库存模型是严格的：菜谱所需食材必须已在库存中；采购/缺货补货放 G2。
- 预算用周预算 / 7 作为日预算。
- 份量用“家庭份量单位 = 成员份量系数之和”；每个成员按自己的系数取营养。
- 过敏原按食材展开；未知状态不放行。

## 6. G1 明确不做

- LLM 抽取/提议/Critic/修复/RAG/解释。
- 前端页面。
- B 食堂 28 天报告。
- 200 家庭正式评测。
- PDF/图片/偏好记忆/多智能体。

## 7. 下一步（G2）

- 7 天计划、采购清单、包装取整、预算 3% 容差。
- 库存消耗与缺货补货，不再用“全库存”fixture。
- 计划版本/diff/回滚。
- 先保持确定性内核，LLM 在 G3 再接。

## 8. 相关文档

- 需求：`../食衡-需求文档-v1.2.md`
- 设计：`../食衡-设计文档-v1.0.md`
- 评测：`../食衡-评测方案-v1.0.md`
- 启动包：`../食衡-项目启动包.md`
- G0：`../docs/g0/`
- ADR：`../docs/adr/`