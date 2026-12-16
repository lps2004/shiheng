# G4 AI 评测报告

数据来源：本机 Ollama `qwen2.5:7b`，21 个计划 × 每个能力 3 次 = 63 次/能力，共 189 行。

- **本轮数据**：2026-12-16 在 G6 精度改动（`NUTRIENT_SCALE=100`、0.1g 求解网格、统一克数口径）之后重跑，为当前代码口径。
- **上一轮数据**：2026-12-15 的旧口径保留在 `eval/reports/g4-pre-g6/`，只作对比，不作为简历数字。
- `metrics.csv`：逐次记录 `llm_latency_ms`（模型调用）、`total_latency_ms`（端点端到端）、prompt/completion tokens、source、fallback_reason、issues/applied/changed_items。
- `summary.json`：按 critique/explanation/improvement 聚合的 P50/P95、schema 合法率、fallback 率、applied_rate。
- `eval.db`：本次评测使用的 SQLite 计划与 `ai_runs`；已被 `.gitignore` 的 `*.db` 忽略，不提交。

## 本轮结果（2026-12-16）

| 能力 | 次数 | schema 合法 | fallback | P50 | P95 | prompt/completion 均值 |
|---|---:|---:|---:|---:|---:|---:|
| Critic | 63 | 95.24% | 4.76%（3/63） | 3549 ms | 5507 ms | 1035.5 / 192.2 |
| Explanation | 63 | 100% | 0% | 1450 ms | 1913 ms | 1011.6 / 81.1 |
| Improve（复用 Critic） | 63 | 95.24% | 4.76%（3/63） | 1764 ms | 5650 ms | 1356.8 / 27.6 |

- Improve `applied_rate = 63.49%`（40/63），applied 样本平均改动 26.88 个餐位；按模板：h1 18/21、h2 19/21、h3 3/21。
- 3 次 Critic fallback 全部是 `invalid_llm_output`（qwen2.5:7b 偶发非法 JSON，走规则兜底），不是服务报错；其中 1 次 Improve 因此未 applied，另 2 次是 LLM 提议不可行后保留原计划。

## 与上一轮（2026-12-15）的差异

| 能力 | 上一轮 P95 | 本轮 P95 | 说明 |
|---|---:|---:|---|
| Critic | 6868 ms | 5507 ms | 更快；但出现 3 次 `invalid_llm_output` 兜底（上一轮 0 次） |
| Explanation | 2016 ms | 1913 ms | 基本一致 |
| Improve | 5644 ms | 5650 ms | 基本一致；applied 66.67% → 63.49% |

差异来自 LLM 采样随机性（temperature 0.1 仍非确定）与机器负载；结论方向不变：Critic/Explanation 稳定，Improve 的 applied 主要受 h3 六口之家“提议不可行”限制。

## 读法

- **Critic / Explanation**：单次 LLM 调用，`total_latency_ms` 与模型调用接近。
- **Improve**：包含“复用 Critic + LLM 提议 + CP-SAT 重规划 + Verifier”；P95 5.65s 是 **已有最新 Critic** 的路径。首次单独调用 improve（没有先调 critique）会多一次 Critic 回合；上一轮手工测得约 9.4s，本轮未复测，引用需注明“上一轮手工实测”。
- 本地 Ollama 没有按 token 账单，`summary.json` 只给 token 总数，不给货币成本。
- 这不是 200 家庭全量评测，也不是并发/冷启动评测；不要把这里的数字扩展成“生产 P95”。

复现：

```powershell
cd C:\Users\lps\Desktop\项目\食衡\shiheng
.\.venv\Scripts\python.exe -m shiheng.evaluation.g4_eval --per-household 7 --repeats 3 --out-dir eval/reports/g4
```