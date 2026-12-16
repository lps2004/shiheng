# G4 AI 评测报告

数据来源：本机 Ollama `qwen2.5:7b`，21 个计划 × 每个能力 3 次 = 63 次/能力，共 189 行。

- `metrics.csv`：逐次记录 `llm_latency_ms`（模型调用）、`total_latency_ms`（端点端到端）、prompt/completion tokens、source、fallback_reason、issues/applied/changed_items。
- `summary.json`：按 critique/explanation/improvement 聚合的 P50/P95、schema 合法率、fallback 率、applied_rate。
- `eval.db`：本次评测使用的 SQLite 计划与 `ai_runs`；已被 `.gitignore` 的 `*.db` 忽略，不提交。

## 读法

- **Critic / Explanation**：单次 LLM 调用，`total_latency_ms` 与模型调用接近。
- **Improve**：包含“复用 Critic + LLM 提议 + CP-SAT 重规划 + Verifier”；P95 5.64s 是 **已有最新 Critic** 的路径。首次单独调用 improve（没有先调 critique）仍会多一次 Critic，约 9.4s。
- 本地 Ollama 没有按 token 账单，`summary.json` 只给 token 总数，不给货币成本。
- 这不是 200 家庭全量评测，也不是并发/冷启动评测；不要把这里的数字扩展成“生产 P95”。

复现：

```powershell
cd C:\Users\lps\Desktop\项目\食衡\shiheng
.\.venv\Scripts\python.exe -m shiheng.evaluation.g4_eval --per-household 7 --repeats 3 --out-dir eval/reports/g4
```