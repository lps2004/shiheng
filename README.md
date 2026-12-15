# 食衡 · shiheng（G1 + G2 确定性内核）

约束驱动膳食规划系统的代码仓库：**先把硬约束、营养计算、验证器做对，再接 LLM。**

当前状态：**G1 一天计划 + G2 七天采购/重规划/FEFO/22 菜谱严格多样性已跑通；LLM、前端、B 食堂 28 天报告均未开始。**
代码状态：`main` 分支；G1 首个提交 `3ca9c66`。

---

## 1. 当前能做什么

- 加载 25 个食物、22 个菜谱、3 个家庭、25 条价格。
- 按过敏原、饮食模式、厨具、时间做候选过滤。
- G1：用 OR-Tools CP-SAT 生成 1 天计划（3 餐 × 主菜/配菜/主食），严格库存、不采购。
- G2：生成 7 天计划，期初库存抵扣 + 按包装采购，输出采购清单。
- 硬约束：过敏原、预算、库存、每位成员的营养窗口、份量、餐次完整。
- 独立 Verifier 复算过敏原/营养/预算/库存/成本/份量，并核对采购包装。
- 20 个 G1 种子错误全部被 Verifier 捕获；G2 另有包装/成本/总额种子错误测试。
- `plan_one_day`、`plan_week`、`replan_week`、`diff_plans`、`as_next_revision`。
- 重规划：改预算、加过敏原、换库存、冻结某天。
- FEFO：按到期日先到先用分配库存；采购清单记录 `stock_used_g/stock_left_g`。
- 两个 smoke：G1 3 家庭 ×1 天；G2 10 个家庭场景 ×7 天。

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

# G1 smoke
.\.venv\Scripts\python.exe -m shiheng.evaluation.smoke

# G2 smoke（10 场景 × 7 天，约 50 秒）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g2_smoke
```

> 不要用当前 shell 里的 `python` 别名；用 `py -3.13` 或 `.venv\Scripts\python.exe`。

## 3. 当前实测结果

### G1：1 天 × 3 家庭

| 家庭 | 状态 | 通过 | 成本 | 求解耗时 |
|---|---|---|---:|---:|
| h1 两口之家 | optimal | ✅ | ¥38.64 | 12 ms |
| h2 四口之家 | optimal | ✅ | ¥57.36 | 24 ms |
| h3 六口之家（牛奶/虾过敏） | optimal | ✅ | ¥88.02 | 20 ms |

### G2：7 天 × 10 个家庭场景

- 10/10 通过；硬约束违规 0；全部在周预算 ×1.03 内。
- 成本范围 ¥6.0–¥714.5；采购食材 1–16 个。
- 求解耗时 5.02–5.07s（5s 上限 + 8 workers；状态为 feasible，不是最优证明）。
- 严格多样性上限：主菜 ≤4、配菜 ≤6、主食 ≤7；低库存三家庭分别出现 18/17/15 个独特菜谱。
- 10 个场景 = 3 个基础家庭 × 不同库存系数，不是 10 个独立家庭。

### 质量门禁

- 测试：27 passed。
- 覆盖率：总 83%；nutrition 100%、verifier 87%、solver 85%。
- Ruff：all checks passed。
- mypy：22 source files，no issues。
- 数据：`data/fixtures/manifest.json`（synthetic，status=draft）。

> 这些是 G1/G2 fixture 结果，不是简历数字。P95/成本/准确率要等 G6 的 200 家庭评测。

## 4. 目录

```text
shiheng/
  src/shiheng/
    shared/        # ID、错误、单位、金额
    catalog/       # 食物/菜谱/价格/家庭模型 + fixture 加载
    nutrition/     # 营养计算 + 每人目标 + 份量系数
    planning/      # 候选过滤 + CP-SAT + 采购 + 版本 diff
    verifier/      # 独立校验 + 20 个种子错误 + grocery 校验
    evaluation/    # G1/G2 smoke 评测
  data/fixtures/   # 25 食物/22 菜谱/3 家庭/25 价格 + manifest
  tests/           # 27 个测试
  eval/reports/    # G1/G2 CSV/JSON
```

## 5. 关键约束

- CP-SAT 是硬约束的唯一裁决者；LLM 还没接入，也不允许产营养数字。
- 计划必须通过独立 `verifier` 才能返回。
- G1：菜谱所需食材必须已在库存中；G2：允许按包装采购，但采购量必须是整数包。
- G2 预算用周预算 ×1.03；G1 预算用日预算。
- 份量用“家庭份量单位 = 成员份量系数之和”；每个成员按自己的系数取营养。
- 过敏原按食材展开；未知状态不放行。
- `waste_g` 只算包装取整 surplus，不把周结束后仍可食用的库存算成浪费。

## 6. 当前明确不做

- 批次级“先到期先用”；目前 FEFO 是对计划总用量做批次分配，不是按天排程。
- 单 worker 严格多样性求解的稳定性；h3 低库存 5s 单 worker 可能 UNKNOWN，需降级/调参。
- LLM 抽取/提议/Critic/修复/RAG/解释。
- 前端页面、FastAPI/DB、B 食堂 28 天报告、200 家庭正式评测。

## 7. 下一步

1. G3：FastAPI + Postgres/Alembic + LLM 接入边界。
2. G4–G6：AI 决策点、RAG/解释、200 家庭正式评测。
3. 先保持确定性内核，LLM 不允许绕过 Verifier。

## 8. 相关文档

- 需求：`../食衡-需求文档-v1.2.md`
- 设计：`../食衡-设计文档-v1.0.md`
- 评测：`../食衡-评测方案-v1.0.md`
- 启动包：`../食衡-项目启动包.md`
- G0：`../docs/g0/`
- G1 完成记录：`../docs/g1/G1-完成记录.md`
- G2 完成记录：`../docs/g2/G2-完成记录.md`
- ADR：`../docs/adr/`