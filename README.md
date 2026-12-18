# 食衡 · shiheng（G1–G38）

约束驱动膳食规划系统的代码仓库：**先把硬约束、营养计算、验证器做对，再接 LLM。**

当前状态：**G1–G38 已完成：G1 一天计划、G2 七天采购/重规划/FEFO/22 菜谱严格多样性、G3 FastAPI/PostgreSQL/Alembic/版本持久化/容器部署、G4 真实 Ollama LLM 评审/解释/改进闭环、G5 React 界面与 Nginx 生产容器、G6 200 合成家庭 ×3 正式评测、G7 食堂 B 28 天只读报告、G8 一键部署 + CI + 12 E2E + 15 分钟 Demo + proof map；G8+ 补做 Playwright 浏览器级 UI E2E 并已推送 GitHub 实跑 Actions 四 job 全绿；G9 完成 P1-AI 约束理解 + 澄清追问 + 输入 Guardrails（自然语言 → 草稿 → 派生家庭 → CP-SAT/Verifier 计划），CI run 49728630984 四 job 全绿；G10 完成 P1-AI 指南 RAG 问答闭环（语料摄取 → pgvector + 词法混合检索 → 查询拆解 → 两轮充分性审查/拒答 → 带引用回答 → 确定性引用校验），CI run 49739356938 四 job 全绿；G11 完成 P1 前端 AI 界面——指南问答页（分节断言 + 引用卡片 + 引用校验摘要 + 拒答 gap）与智能录入页（对话式澄清 → 约束草稿 → 确认落库派生家庭），CI run 49745860265 四 job 全绿；G12 完成 P1 评测——RAG 消融实验（5 配置 ×100 题：full / no_rag / no_lexical / no_rerank / no_citation_verification）与 LLM Judge 五维文本质量评分（50 份，qwen2.5:7b）及人工校准工具链（无真实人工评分时状态 awaiting_human_ratings，不宣称相关性 ≥0.70）；另有 AI 模拟评分占位工具链（3 个 AI 模拟 rater ×50 样本，`status=simulated_ai_ratings`、`passed=null`，仅验证校准工具链，非真实人工评分）；G13 完成 P1 评测增强——重复运行方差 + 多模型对比（`qwen2.5:7b` vs `qwen2.5:3b`，各 3 次 ×100 题）；G14 完成 P1 偏好记忆后端——显式反馈事件与派生偏好档案、5 个反馈/档案 API、CP-SAT 软目标影响下一周排序且不越过 Verifier 硬约束、迁移 0006，fixture 22 菜谱 ×3 家庭评测 12 场景全部通过 Verifier 与预算（合成探针，非真实用户语料）；G15 完成 P1 家庭只读共享链接后端——`plan_share_links`（迁移 0007）、令牌只存 SHA-256 且只返回一次、默认 7 天可撤销、公开只读投影字段白名单去 PII、未知/撤销/过期统一 404，安全探针 8/8 场景通过（合成 fixture 探针）；G16 完成 P1 MCP 工具服务——FastMCP stdio 服务暴露恰好 5 个窄工具（list_households / search_recipes / list_plans / generate_plan / replan_plan），每次调用写 `mcp_tool_calls` 审计（迁移 0008），计划写入经 PlanningService + CP-SAT + 独立校验器，协议/审计探针 12/12 场景通过（内存客户端 + 真实 stdio 子进程；合成 fixture 探针）；G17 完成 P1 家庭计划 PDF 导出（FR-H-16 PDF 部分）——owner `GET /api/v1/plans/{plan_id}/export.pdf` 与共享令牌 `GET /api/v1/shared/plans/{token}/export.pdf` 输出 A4 打印版 PDF（菜单/采购清单/预算摘要；公开版仅渲染 G15 白名单投影、0 PII），ReportLab STSong-Light CID 字体 + pypdf 解析验收，探针 10/10 场景通过（合成 fixture 探针）；G18 完成 P1 食堂报告 PDF 导出（FR-C-13）——`GET /api/v1/canteen-reports/{report_id}/export.pdf` 输出 A4 打印版 PDF（摘要/28 天菜单/营养/成本/采购包装/产能/一致性；非 ok 报告只出冲突诊断，不伪造菜单数字），抽取共享 `pdf_layout`，探针 10/10 场景通过（合成 canteen-800 fixture 探针）；G19 完成 P1 食堂报告调整/重算（FR-C-12）——`POST /api/v1/canteen-reports/{report_id}/recalculate` 支持预算/营养标准/产能/换菜四类调整，CP-SAT 全量重解保持硬约束、独立校验器校验换菜，新报告为不可变推导版本（`version`/`parent_report_id`/`adjustments`/`parameters` 快照，迁移 0009），任务/重试/PDF 修订行与调整记录同步接入，探针 10/10 场景通过（合成 canteen-800 fixture 探针）；G20 完成 P1 食堂报告发布/锁定/克隆（FR-C-11）——`POST /api/v1/canteen-reports/{report_id}/publish` 发布即锁定（`locked`/`published_at`/`publication_note`，仅一致 `ok` 报告可发布、重复发布 422、payload 永不改、迁移 0010），锁定后重算/重试同步拒绝，`POST /api/v1/canteen-reports/{report_id}/clone` 生成未锁定 v2 分支并支持继续重算/再克隆，PDF 增加发布状态/时间/备注行，探针 10/10 场景通过（合成 canteen-800 fixture 探针）；G21 完成 P1 食堂报告前端增强——`web/` 食堂报告页接入 PDF 下载（`Content-Disposition` 文件名 + blob 下载）、发布并锁定（可选备注 ≤200 字）、克隆新版本（自动切换并展示父链）、调整并重算（总预算/午餐可用工时至少一项、本地校验、202 任务轮询成功切新版本）、历史版本/草稿·已发布状态、动作互斥与上下文归属（旧任务完成不劫持当前选择）、失败保留输入可重试，以及 `@media print` A4 打印 CSS；前端 6 files / 19 tests passed + 构建成功，本地 Edge + 临时 SQLite 后端 + Vite 活栈跑通食堂 E2E 3/3（新增 PDF/发布锁定/克隆/重算全流程），1440×900 与 390×844 视觉抽查无横向溢出、打印媒体样式实测隐藏操作区且菜单 2 列（合成 fixture 前端界面，不改后端契约）；G22 完成 P1 食堂基线对比与价格敏感性（FR-C-14 / FR-E-12）——新增确定性 7 天循环规则基线（`rule-cyclic-7day-v1`，不调用 CP-SAT/不做成本优化，280 entries/32 唯一菜品/独立 verifier 0 违规/营养 756/756/成本 35,926,272 cents）、`POST /api/v1/canteens/{id}/reports?objective=feasible|cost` 成本目标入口（报告新增 `objective_mode`，API 传入 Settings 时限）、只读 `GET /api/v1/canteen-reports/{report_id}/baseline-comparison`（双方独立验证、10 项公平检查、5 个确定性价格冲击仅重算固定菜单不重优化、敏感性区间与 caveats、参数与 fixture 快照不一致时 422），10 场景评测全通过（合成 fixture，非真实人工菜单或真实食堂降本 claim）；G23 完成 P1 食堂报告前端基线对比闭环——食堂页新增「生成成本目标报告」按钮（`POST ?objective=cost`，默认「生成 28 天报告」保持旧 URL/行为）、报告工具栏显示生成目标与成本目标/可行解 chip、新增可延迟加载的「基线对比」tab（`GET /baseline-comparison` 展示候选/规则基线/成本差、10 项公平检查、5 个价格冲击敏感性表、口径与边界及原始 caveats、加载/错误重试与按 `report.id` 隔离的异步上下文），前端 6 files / 22 tests passed + 构建成功、本地 Edge 活栈 `canteen.spec.ts` 4/4、1440×900/390×844 无横向溢出（窄屏敏感性表容器内横向滚动）与 print 媒体抽查通过（纯前端，不改后端契约；合成 fixture 界面，不写真实食堂降本/全局最优）；G24 完成 P1 公开资料校准 + 外部参考——联网整理并逐条登记 8 个公开来源（S01–S08：高校/机关食堂采购价公示、校园餐价格监测、学校/机关食堂菜单、小学/初中带量食谱、高校学生食堂 65% 食材占比政策，均含 URL/机构/日期/原文引文），新增离线确定性评测 `g24_public_reference_eval` 与 6 个单测：34 条公开采购价归一化为 CNY/kg 后映射到 16 个 fixture 食材，16/16 落在 fixture/公开 0.5–3.0 倍量级检查内（factor 0.8333–2.7778）；公开菜单正价 0.30–20.00 CNY 与 fixture 60 道菜单菜食材成本 0.36/2.22/10.75 CNY（min/median/max）仅并列不判定；fixture 人均日预算 16.96 CNY、餐标合计 17.50 CNY，按 65% 政策口径换算隐含营业额下限 26.10/26.92 CNY 仅作参考；带量食谱 6 类克重 5/6 重叠（tofu 不重叠如实保留）；不修改 fixture、不写真实食堂降本/全局最优/真实企业基线，证据 `eval/reports/g24/{summary.json,food_price_comparisons.csv,manifest.json}`；G25 完成 P1 FR-H-06 库存拍照多模态确认闭环——`VisionClient` 端口 + OpenAI-compatible 视觉适配器（默认 Ollama `qwen2.5vl:7b`，可配 `SHIHENG_VISION_BASE_URL/MODEL/TIMEOUT_S/API_KEY/DISABLE_THINKING/CONFIDENCE_THRESHOLD/MAX_IMAGE_BYTES`，支持 NVIDIA build.nvidia.com 免费 API 的 `SHIHENG_VISION_API_KEY` 与关闭思考输出）与脚本化 `FakeVisionClient`；图片 MIME/Base64/大小/魔数守卫、25 类 catalog 食材绑定、严格 JSON、未知/重复超限拒绝；识别只产 `InventoryPhotoDraft`（不直接入库、不进入计划），低置信度 `<0.75` 必须逐项确认（未确认 422 + `food_ids`），确认后才单事务写 `inventory_lots` 并更新家庭库存（迁移 0011），支持列表/详情/放弃/重启恢复/跨家庭隔离；前端家庭页新增「库存拍照」面板（JPG/PNG/WebP ≤5MB 预览、识别中/失败重试、逐项勾选、低置信度确认、克重/保质期校验、确认入库/放弃草稿、切换家庭异步隔离）；本地 Edge + 临时 SQLite + Vite 活栈（脚本化 `FakeVisionClient`）1 个浏览流程通过，1440×900/390×844 无横向溢出；默认后端 245 passed / 12 deselected、e2e-faults 4 passed、ruff/mypy 123 文件通过，前端 7 files / 29 tests + build 通过；明确：脚本化 fixture 只证明协议/状态机/持久化/UI，尚无真实 VLM 推理与 FR-E-11 图片评测（50–100 张、食材 F1、数量 MAPE、人工修正率）；NVIDIA API 配置已接入并有 mocked 测试；2026-12-17 使用本机既有 key 实测 Nemotron 3 Nano Omni 经真实 FastAPI 路由识别一张 AI 生成测试图成功（201，4.45s，egg 100g@0.95、rice 500g@0.9），仅证明真实调用连通与 JSON 合同可解析，该图为生成图、不是 FR-E-11 评测、不写准确率；G26 完成 P1 FR-E-11 真实照片图片评测（初版 13 张试点 → 50 张 → 100 张真实公开照片，达到 FR-E-11 要求的 50–100 张上限）——`data/reference/g26_vision_eval_set.json` 登记 100 张 2026-12-17 访问核验的 Pexels 真实食物照片（99 张 `Pexels License (page shows Free)` + 1 张页面显示 `Free to use (CC0)`，上传者 Pixabay；每张含来源页/作者/许可文本/下载 URL/访问日期/sha256/bytes/期望 food_id；`ai_generated=false`；图片仅缓存本地 gitignored 目录，不随仓库分发；覆盖 24/25 个 catalog 食材，`pork_loin` 仍缺可靠公开图）；`g26_vision_eval`（`p1-vision-image-eval-v1`）复用生产 prompt/上传守卫/严格 JSON 解析/重复合并语义，评测食材 micro/macro F1、逐食材 TP/FP/FN、精确集合匹配、低置信度、失败率、延迟，以及仅在存在克重真值时计算的 MAPE 和仅统计已审核 reviewer 行的人工修正率；2026-12-17 用 NVIDIA 免费 API `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`（关闭 thinking、单次无重试）实跑 100 张真图：ok 81 / schema_error 15（14 个 `invalid JSON from LLM` + 1 个 `grams=0` 校验失败）/ unknown_food 4（输出 catalog 外食材被严格合同整份拒绝）/ api_error 0，micro Precision 0.8404 / Recall 0.6991 / F1 0.7633（TP79/FP15/FN34）、macro F1 0.723、集合完全匹配 69/100=0.69，延迟 mean 4173.7ms / median 3725.0ms / P95 7038ms / max 13517ms，低置信度 1/94=0.0106；公开图无称重克重真值，**数量 MAPE `not_evaluated/null`**；无人工审核，**人工修正率 `pending/null`**（输出 100 行待审模板）；这是 100 张真实照片单次评测，**不是企业现场准确率**；默认后端 254 passed / 12 deselected、ruff/mypy 124 文件通过；G27 完成 P1 家庭页反馈/导出/只读分享前端闭环——家庭页新增「口味反馈与偏好」面板（展示档案摘要与最近反馈、对当前计划菜品提交喜欢/不喜欢/太麻烦的显式反馈、删除单条反馈、两步内联确认清空档案），新增「导出与只读分享」面板（下载 owner 家庭计划 PDF、校验 1–90 天有效期并创建一次性显示的只读分享链接、复制链接、查看状态与撤销），新增独立公开只读页 `/shared/plans/:token`（不渲染主应用 TopBar/Sidebar、不请求家庭数据，仅展示白名单菜单/采购摘要/版本/总成本/到期时间并支持公开 PDF 下载；撤销后统一提示不可用）；异步动作按 household/plan 上下文与卸载状态隔离、写动作互斥，修复家庭页栅格在 1280/390 宽度下的横向溢出（`.workspace`/`.layout` 最小列约束）与移动端分享 URL 输入框被 flex-basis 撑高的问题；前端 12 files / 39 tests passed + 构建成功，本地 Edge + 临时 SQLite + Vite 活栈全量 E2E 10/10（新增 G27 反馈→删除→清空、PDF `%PDF-` 头、创建/撤销分享链接、公开页只读与撤销后失效闭环），1440/1280/390 页面横向溢出 0（计划板内部横向滚动）、键盘 focus-visible 与公开页 1440/390 视觉抽查通过；纯前端改动，不改后端契约/迁移/评测口径，不写真实用户偏好/分享统计；G28 完成 P1 视觉输出解析鲁棒性与未知食材过滤——生产视觉解析器改为从首个 `{` 提取首个完整 JSON 对象（容忍尾随额外 `}`、重复对象与 markdown fence），仅在字符串外括号栈可平衡时补缺失尾部闭合符，保留 `VisionExtraction`/`VisionItem` `extra="forbid"`、`grams (0,5000]`、`confidence [0,1]` 严格校验；非空输出中的 catalog 外 food_id 逐项忽略并写入草稿新增字段 `unknown_food_ids`（默认 `[]`，旧 payload 兼容，无新迁移），全未知且无已知 catalog 食材仍整份拒绝且无草稿/AI run，空 items 仍允许空草稿；`AIRun.output` 记录 `unknown_food_ids`，前端库存拍照面板展示 `role="note"` 忽略提示；新增独立 `g28_vision_eval` 通过 G26 同一 100 张 Pexels 真图与 NVIDIA 免费 API（`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`，关闭 thinking，单次无重试）在 `eval/reports/g28` 真实评测：ok 100 / schema_error 0 / unknown_food 0 / api_error 0，忽略未知食材 7 例 21 项，micro Precision 0.7609 / Recall 0.9292 / F1 0.8367（TP105/FP33/FN8），macro F1 0.7964，集合完全匹配 79/100=0.79，低置信度 1/138=0.0072，延迟 mean 3972.3ms / median 3810.5ms / P95 6112ms / max 8013ms，数量 MAPE 保持 `not_evaluated/null`、人工修正率保持 `pending/null`；**G26 报告保持原样，单次采样且模型输出非确定性，G28 与 G26 差值不能当作纯解析收益，仍不是企业现场准确率**；后端默认 261 passed / 12 deselected（G28 新增 7 个测试）+ e2e-faults 4 passed + ruff 通过 + mypy 125 文件 0 错，前端 12 files / 40 tests passed + 构建成功；G29 完成剩余 P1 外部真实数据联网补充——登记 4 个公开称重数据集与 5 个公共食堂采购/带量菜单来源（明确不能替代真实企业基线/现场降本），从 Nutrition5k（CC BY 4.0）按确定性规则抽 10 类 catalog 食材 ×2 个单食材餐盘（20 张 640×480 overhead 实拍，含逐食材称重克重）建独立外部称重子集，并补 2 张 Wikimedia Commons 生猪肉里脊真图（PD-user / CC BY-SA 3.0/GFDL，非猪五花/猪排/熟食）；`g29_external_supplement_eval` 复用生产 prompt/严格解析与 NVIDIA 免费 API 单次无重试实测：称重子集 ok 20/schema 0/unknown 0/api 0，micro P 0.9474 / R 0.9 / F1 0.9231（TP18/FP1/FN2）、macro F1 0.88、集合完全匹配 18/20=0.9，**匹配项覆盖率 18/20=0.9、matched-only MAPE 184.07%、MAE 115.333g（median APE 83.5%，max 1462.5%：32g 米饭预测 500g）**；pork_loin 补充 2 例 ok 2，1/2 正确、1/2 误判 salmon（micro P/R/F1 0.5、精确匹配 1/2），无称重真值 MAPE 为 null；G26/G28 报告与口径不变（其 MAPE 仍 `not_evaluated/null`、人工修正率仍 `pending/null`），真实企业历史消耗/浪费与现场降本实验、G26/G28 人工逐张审核仍不能由联网搜索替代；后端默认 268 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 127 文件 0 错；G30 完成剩余 P1 真实数据缺口的公开 external proxy 补充——登记 FPB（CC BY-NC 4.0）、MT-Bench Human Judgments（CC BY 4.0）、AI-ServicesBB Food Waste（CC BY 4.0）并明确 4 个仍不可替代项；从 FPB train 抽 9 张独立称重份量（broccoli/egg/rice 各 small/average/big，78/137/208g、45.8/89.4/135.2g、46.6/95.3/143.0g）复用生产 prompt/解析与 NVIDIA 免费 API 单次无重试实测：ok 9/9，micro P 0.75 / R 1.0 / F1 0.8571（TP9/FP3/FN0，3 个 FP 均为 broccoli 图误报 cabbage/菜花干扰），macro F1 1.0，精确集合 6/9=0.6667，matched-only MAPE 207.96% / MAE 168.678g（覆盖率 1.0，rice 三张均预测 500g，再次证明克重估计不可靠）；派生 MT-Bench 人类多数投票 vs GPT-4 exact 68.43%（1,232 pair；非平局 87.05%）仅作 LLM judge 一致性代理；派生 Food Waste 16 receipt 均值退回率 29.30%（范围 6.18%–54.76%）仅作剩餐量级参考，未做视觉模型图片预测；G26/G28/G29 报告原样保留（G26/G28 MAPE 仍 `not_evaluated/null`、人工修正率仍 `pending/null`），真实企业食堂基线/现场降本、G26/G28 人工审核、G12 真实人工评分与真实家庭反馈仍不能联网替代；G31 完成剩余 P1 四类真实数据缺口的**临时公开代理包**——登记 5 个在用公开数据源（Principato 2023 意大利企业食堂公开聚合、JFB、RAGTruth、HealthCLBench、Food.com 用户-菜谱交互）并记录 3 个考虑未用来源（Wiley SI S2 xlsx 403、ScienceDB 限制获取、FoodSense），四类缺口均标 `temporary_proxy_in_use_until_*` 且 `real_data_status=pending`：食堂代理记录约 490 餐/日、餐价约 5 欧元的单企业纵向聚合（基线约 50 kg/日、2018 均值 37.37、2019 均值 30.52 kg/日，waste/sales 2.9%→1.2%→0.6%，示意日均浪费成本 71.05→14.70 欧元/−56.35 欧元，非企业审计财务）；G26/G28 代理采用 JFB 1,000 张人工校验最终标注（831 meal、mean 5.05 食材、480.01 kcal，无 AI 原始输出/修正标记，人工修正率仍 `pending/null`）；G12 代理采用 RAGTruth test 2,700 条人工幻觉标注（943 含幻觉 34.93%）与 HealthCLBench 1,103 案例/4,931 条医学审核 rubric（负向 24.13%，CC BY-NC-SA 4.0），不计算 G12 Spearman；家庭代理采用 Food.com 交互子集 698,901 行/25,076 用户/160,901 菜谱（有效评分 681,944，4–5 星 94.72%，无分享事件 `share_usage_events=null`）；G31 不改 G12/G26/G28/G29/G30 原报告（G12 仍 `awaiting_human_ratings`，G26/G28 MAPE 仍 `not_evaluated/null`、人工修正率仍 `pending/null`），公开代理后期必须用真实企业数据/人工审核/人工评分/家庭数据替换；默认后端 273 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 128 文件 0 错；G32 完成 P1 MinIO 对象存储接入（库存拍照原图持久化与原图读取）——新增 `ObjectStorage` 端口 + `MinioObjectStorage` 适配器（`ensure_bucket`/`put`/`get`/`delete`、缺失对象 `NoSuchKey` 返回 `None`、连接/权限异常统一 `STORAGE_UNAVAILABLE` 503）、`InventoryPhotoDraft` 新增可选 `image_object_key`（旧 payload 默认 `null`、无新迁移）、`analyze` 在视觉调用前存原图并按 `draft_id` 唯一键存储、视觉/解析/写库失败清理已存原图且不写草稿/AI run/库存、`GET .../inventory-photos/{draft_id}/image` 按 household + 校验和返回原图（`Cache-Control: private, no-store` + `nosniff`，缺失 404、篡改/未配置存储 503）、`discard` 后清理已存原图、Compose 新增 `minio` 服务/持久卷与 api 配置（`SHIHENG_OBJECT_STORAGE_BACKEND=minio`，测试默认 `disabled` 保持无对象存储旧行为；MinIO 官方镜像 2026-09 从 Docker Hub/Quay 下架，改用 Pigsty drop-in 社区镜像 `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` 并固定 digest）；本地用 MinIO 兼容服务端实测原图写入、重启读取与弃稿删除，Compose 活栈由 CI 验证；默认后端 285 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 129 文件 0 错；首次 CI run 50216874254 暴露官方 `minio/minio` 镜像已被下架，改用 Pigsty 社区镜像 `01e444c` 后 run 50217764809 四 job 全绿；G33 完成剩余 P1 四类真实数据缺口的扩大公开临时代理——联网新增 5 个在用代理（Latvian 4 校 5 天 5,751 餐直接称重原始微数据、Orr & Goossens 2024 企业食堂 6 个月公开聚合、FoodNExTDB 9,263 图/7 位营养专家 EWR 基准、SummEval 1,600 摘要×8 位评分者 51,200 个 1–5 维人工评分、OLIO 19 个月 >17 万条食物分享 listing 聚合）和 4 个考虑未用来源，四类缺口仍 `real_data_status=pending`、不改写 G12/G26/G28/G31 原报告，不伪造 G12 Spearman/人工修正率/企业台账/分享事件；默认后端 297 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 130 文件 0 错；代码/证据 `4c92443` + README `4a29e9e` 推送后 run 50223819717 四 job 全绿；G34 完成可选 Sentry 错误监控接入（后端 `sentry-sdk 3.1.0` + 前端 `@sentry/react 11.28.0`，默认关闭，仅配置 DSN 时初始化；后端 `create_app` 早初始化，使用 Sentry 3.1 `data_collection` 禁用用户/请求体/Cookies/query/栈变量等采集，并由 `before_send`/`before_send_span`/`before_breadcrumb` 递归脱敏分享令牌、敏感头/键与 URL query/fragment；前端仅 `VITE_SENTRY_DSN` 非空时初始化并挂载 React ErrorBoundary（可刷新 fallback）；离线 TestClient + `_NoopTransport` / Vitest mock 验证，无真实 Sentry DSN 线上投递验证；默认后端 308 passed / 12 deselected + e2e-faults 4 passed + ruff/mypy 131 文件通过，前端 14 files / 47 tests + build 成功；`docker compose config --quiet` 通过；代码 `76b8b19`）。G35 完成 P1 多食堂/多地区配置（需求 4.2 / FR-C-01）——新增合成区域价格系数 `data/canteen/region_prices.json`（CN 1.00 / CN-SH 1.08 / CN-GD 0.95，全部 `synthetic=true`、`data_version=canteen-region-fixture-2026.12`，是明确标注的合成示例系数，不是真实地区市场价）与额外食堂配置 `data/canteen/canteens.json`（`canteen-500-east` 500 人/CN-SH/三餐 5.50·8.00·6.00/总预算 280000；`canteen-320-south` 320 人/CN-GD/三餐 4.80·6.80·5.30/总预算 150000），默认 `canteen.json`（canteen-800）内容与事实/成本输出逐项保持不变；`load_canteen_catalogs()` 默认食堂在前、校验重复 id/重复或未知 region、缺失可选文件时兼容旧单食堂目录（CN=1.00），非 1.00 指数按 4 位小数 ROUND_HALF_UP 换算价格；后端 `ApiState` 改持有 `canteen_catalogs/services/exports` 映射并共享报告仓储，`CanteenReportService.get` 按 canteen 隔离，`CanteenTaskManager` 兼容单 service 与多 service 路由；`GET /api/v1/canteens` 支持 `?region=` 过滤并新增 `region`/`region_label`/`currency` 字段，详情/历史/报告详情/基线对比/PDF/发布/克隆/重算按报告归属食堂路由，未知食堂 404（锁定报告重算对非默认食堂仍正确返回 422）；前端食堂报告页新增食堂选择器与地区 chip，切换时清空当前报告/任务/提示，任务/通知/错误携带 `canteenId` 归属校验并把旧异步结果隔离；多食堂价格与求解可行性用合成 fixture 验证（`canteen-320-south` API 生成、PDF、发布锁定、拒绝重算、克隆全链路测试），**不写真实多食堂经营数据或真实地区市场价**；默认后端 315 passed / 12 deselected + e2e-faults 4 passed + ruff/mypy 131 文件通过，前端 14 files / 48 tests + build 成功；`docker compose config --quiet` 通过；代码 `c4c9141`）。G36 完成剩余 P1 四类真实数据缺口的第三轮公开临时代理补充——联网新增 5 个公开聚合来源（Google 2025 企业餐饮 6 店/5 国/13,150 份用户餐食，11.8g/人防浪费 vs 38.2g/人基线，报告相对减少约 31%，派生约 155.17kg vs 502.33kg；UK 2026 工作场所食堂阶梯楔形 RCT 6 店/7 周/26,170 份销售/42 site-weeks，素食选择几率 +41% [28%,55%]、餐均 -26.1kcal/-0.16kg CO2e，但收入 -98.43 GBP [-436.03,239.17]、食物浪费 -8.25kg [-48.38,31.87]、浪费成本 -61.64 GBP [-306.80,183.53] 且 CI 跨 0，不写已降本；MyFoodRepo-273 公开 24,119 图/39,325 多边形/273 类、5,000 私测图/7,865 标注、1 名人工/图，top mAP 0.568/top mAR 0.885，无逐图修正率；HelpSteer2 21,362 样本/10,681 prompt×2、3–5 名标注均 3.41、5 个 0–4 属性，后处理 quadratic weighted κ 0.791/0.793/0.428/0.427/0.548、均值 0.597、估计约 72,844 条回答判定；Foodsharing.de CHI 2026 截至 2025-08 185,000 成员/近 1,000 地区/累计 >2.54 亿 kg/>1,400 万次完成取餐/日均 8,800 次/25 场访谈，派生 18.14kg/次、75.68 次/成员；及 3 个考虑未用来源，Google 原始扫描/UK 原始记录不公开、HelpSteer2 原始逐条标注未下载），四类缺口仍 `real_data_status=pending`、不改写 G12/G26/G28/G31/G33 原报告，不伪造企业台账/降本、人工修正率、G12 Spearman、家庭分享事件；离线确定性评测 `g36_public_proxy_followup` 11 个单测，默认后端 326 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 132 文件 0 错，前端 14 files / 48 tests + build 成功；代码/证据 `243a58c`。G37 完成剩余 P1 四类真实数据缺口的第四轮公开原始/可验证数据代理补强——联网下载并本地聚合 CrowdRAG-25 官方原始逐条人工 RAG 评分（1,352 份 pair 问卷 / 65 主题 / 975 对唯一回答 / 377 条反向重复行 / 420 名标注者 / 6,760 worker slots / 7 维 ×6,760 = 47,320 条 pairwise 人工判定；quality_overall 强制 A/B 且无 N，votes a 3,268 / b 3,492；逐维平均 pairwise rater agreement 45.09%，Krippendorff α 均值 0.1409、范围 0.0724–0.1912，quality_overall 0.1692；RAG 专门但为 pairwise 而非 G12 五维 1–5 分且非 Shiheng 50 条回答评分，G12 Spearman 仍 null、状态保持 awaiting_human_ratings）；核查 DFood-TJ 官方数据页（3,280 张中国住院糖尿病餐食照片 / 91 患者 / 101 类 / 实际称重 / 医院营养科核验 / 3,932 张人工多边形分割，CC0 1.0，PUBLIC，V3，26,203,906,804 bytes≈26.2 GB / 24.4 GiB）与 FoodBD 官方仓库 API 元数据（3,523 jpg / 3,523 标注 txt / 67 类 / 12,575 多边形标注≈3.57/图 / 约 30% 第二标注者交叉复核≈1,057 图 / 1,837 份营养专家复核=52.14%，CC BY 4.0，7,054 文件 / 365,112,103 bytes；原文件下载被 Cloudflare 拦住），均不是对 G26/G28 100 张输出的逐图人工审核，人工修正率与 correction flags 保持 null/false；考虑未用 4 个来源（中国高校食堂照片编码调查限制获取、USDA FoodAPS、MealRec、PUST 双标注餐食图）；企业食堂历史消耗/成本与现场降本、真实家庭反馈/分享事件本轮未找到新的公开原始记录，保留 G31/G33/G36 代理且相关 Shiheng 字段保持 null；四类缺口仍 `real_data_status=pending`、不改写 G12/G26/G28/G31/G33/G36 原报告，不伪造企业降本、人工修正率、G12 Spearman、家庭分享事件；离线确定性评测 `g37_public_raw_proxy` 11 个单测，默认后端 337 passed / 12 deselected + e2e-faults 4 passed + ruff 通过 + mypy 133 文件 0 错，前端未改（G36 基线 14 files / 48 tests + build 成功）；代码/证据 `166c14d`。G38 按用户明确口径新增 P1 公开真实数据验收状态层——接受联网获取的公开真实数据作为当前真实验收替代数据（`data/reference/g38_public_real_data_acceptance.json`，`schema_version=g38-public-real-data-acceptance-v1`），四类 P1 缺口当前状态为 `completion_status=completed_using_public_real_data` / `real_data_status=public_real_data_accepted`，共接受 G31/G33/G36/G37 已登记的 18 个唯一公开真实数据集（企业食堂 5、人工审核 5、G12 人工评分 5、家庭反馈/分享 3），全部保留来源与证据引用 sha256/bytes 指纹；合成 fixture 明确不计入真实数据，历史 G31/G33/G36/G37 报告保持当时 `pending` 快照不改写，Shiheng 自有台账/现场降本、G26/G28 模型输出人工修正率与称重 MAPE、G12 Shiheng 50 条回答 Spearman 与 ≥0.70 校准、Shiheng 分享/反馈事件等私有/特定残差字段列为非阻塞项且不伪造数值；`g38_public_data_acceptance` 离线确定性评测 13 个单测（4/4 缺口接受、18 来源与历史一致、证据指纹与历史报告不变、确定性 manifest、8 类篡改拒绝），默认后端 350 passed / 12 deselected + e2e-faults 4 passed + ruff/mypy 134 文件 0 错，前端未改（沿用 G36 基线 14 files / 48 tests + build 成功）；代码/数据/测试/报告 `b7ebc8e`。**
代码状态：`main` 分支；G1 `3ca9c66`、G2-3 `e021b66`、G3 `bbbbc1a`、G5 `1c60fe1`、G6 `ac7a341`/`4bab8b4`/`2b5adce`、G7 `c8d900d`、部署修复 `adf269b`，G8 见最新记录，G9 `1807dfd`/`49b1889`/`7056ebf`，G10 `2eef56e`，G11 `717fdad`，G12 `2aca929`（模拟评分占位 `5d9b90e`），G13 `aa240be`，G14 `fe62a49`，G15 `e0f3ce7`，G16 `d944c40`，G17 `116549c`，G18 `c809c5c`，G19 `b367f99`，G20 `2914384`，G21 `89cdb3c`，G22 `e9a20e7`，G23 `864c79c`，G24 `d84bfd1`（caveat 文字修正 `f71f74f`），G25 `3572817`，G26 `74dcb36`（13 张试点）、`93614b3`（50 张扩充）、`b9aa30f`（100 张扩充），G27 `731a843`，G28 `8252dc3`（代码/证据）、`cf71721`（README）；G29 `f20c5eb`（代码/证据/评测）、`73243cc`（README）；G30 `dd00e78`（代码/证据/评测）；G31 `4f45d46`（代码/证据/评测）；G32 `9a26241`（代码/测试/Compose）；G33 `4c92443`（代码/测试/数据/证据）；G34 `76b8b19`（后端/前端/测试/Compose）；G35 `c4c9141`（多食堂目录/API/导出路由/前端选择器/测试/数据）；G36 `243a58c`（公开代理来源/4 类缺口 JSON/评测模块/11 单测/报告）；G37 `166c14d`（公开原始/可验证餐食代理来源/3 参考 JSON/评测模块/11 单测/报告）；G38 `b7ebc8e`（公开真实数据验收层/验收 JSON/评测模块/13 单测/报告）。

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
- G3：FastAPI 同步 API；计划生成/读取/历史/重规划；PostgreSQL JSONB 持久化；Alembic 迁移；Docker Compose 部署。
- G4：Ollama `qwen2.5:7b` 真实评审（Critic）、解释、改进提议；改进提议必须经 CP-SAT 重规划和独立 Verifier 才落库；每次 AI 调用写 `ai_runs` 轨迹。
- AI 失败兜底：LLM 不可用/非法 JSON/数字不落地时返回规则兜底或模板解释，不返回违规计划；改进提议不可行时保留原计划。
- G5：React 19 + TS + Vite 前端；家庭选择、7 天餐表、采购清单、AI 评审/解释/改进、版本历史、AI 运行轨迹；Nginx 生产容器反代 `/api`。
- G6：200 个固定 seed 合成家庭 ×3 轮 = 600 次；常规集 97.78%、边界集 55.33%、整体 87.17%；过敏原违规 0、预算内 100%；成功计划 P50 5.9s / P95 6.7s / P99 7.0s。
- G7：食堂 B（800 人 × 28 天 × 3 餐 × 60 菜品）只读报告：CP-SAT 硬约束求解 → 独立 Verifier 复算 → 6 条一致性检查 → 报告持久化；`POST /api/v1/canteens/{id}/reports` 异步任务（202）+ 取消/重试；不可行时输出单约束放宽冲突诊断、不返回菜单；前端「食堂 · 28 天报告」只读页。
- G8：`docker compose up -d --build` 一键部署三容器 healthy（alembic 0003 自动应用）；`.github/workflows/ci.yml` + `scripts/ci.ps1` 本地同构门禁；12 个 E2E（`tests/e2e/`：8 活栈 HTTP + 4 进程内故障注入/无解 fixture）；15 分钟 Demo 脚本与 proof map（`../docs/g8/`）。
- G9（P1-AI）：自然语言约束理解 + 澄清 + 输入 Guardrails：`POST /api/v1/intake/understand | clarify | commit`；输入 Guardrails（空/超长、prompt 注入 17 条正则、医疗边界 12 类词、PII 脱敏不落原文，拦截返回 400 `GUARDRAIL_BLOCKED`）；本地 LLM 只提议 `ConstraintDraft`，代码做词法落地校验（grounding）、月预算 ÷4.3 确定性重算、显式饮食词校正、未知过敏原重路由/已知别名重分类、成员指代校验；最多 2 轮澄清（每轮 ≤3 问）；`commit` 派生新家庭（`hx-*`）持久化到 `custom_households`（迁移 0004）并注册进 Catalog，供 `POST /api/v1/plans` 生成计划；LLM 不可用或连续两次 schema 无效走规则兜底 `needs_form`。
- G10（P1-AI）：指南 RAG 问答 `POST /api/v1/rag/ask`：`data/guidelines/guidelines.json` 原创摘要知识卡 39 条（营养 12 / 过敏原 9 / 预算库存 6 / 食堂 5 / 厨具 3 / 规划 4）；Ollama `bge-m3` 向量（HashingEmbeddingClient 字符 bigram 1024 维兜底）+ pgvector `vector(1024)` 存储（迁移 0005，PG 侧 `embedding <=> :q` 余弦，SQLite 侧 Python 余弦）；索引 `guideline_chunks` 按 model+ids 幂等；混合检索（向量 top20 + bigram IDF 词法 top20，RRF 融合 + `0.50*minmax(vector)+0.50*lexical+0.08*tag_boost` 规则重排，未引入交叉编码器 reranker）；查询拆解 1–3 子查询（失败兜底原问题）；两轮充分性审查（LLM few-shot 纯文本证据，失败走 `lexical≥0.45` 规则兜底；首轮不足用「原问题 + top1 标题」二轮重检），仍不足返回 `refused/insufficient_evidence` + `gap`；带引用回答（失败/不可用走抽取式兜底 top2 原句）；确定性引用校验 `_verify_answer`（引用 id 必须在命中集合、数字必须被原文包含、bigram 覆盖 ≥ `MIN_SUPPORT_COVERAGE=0.22`；无效引用剔除、无支持 claim 删除并记入 `verification.dropped_reasons`，全删则 `refused/citation_check_failed`）；每次问答写 `ai_runs.kind="rag"`（`prompt_version=p1-rag-v1`）。
- G11（P1 前端 AI 界面）：`TopBar` 四页签「家庭 · 一周计划 / 智能录入 / 指南 · 问答 / 食堂 · 28 天报告」。**指南 · 问答**（`RagAskPage`）：调 `POST /api/v1/rag/ask`，`answered` 展示分节断言 + 行内 `[n]` 引用 + 引用卡片（编号 / 标题 / 知识卡 id / 章节 / 来源 / 原文摘要 / 机构官网外链）+ 确定性引用校验摘要行（保留断言、有效引用、剔除原因）；`refused` 展示拒答标题、`refusal_reason` 代码与 `gap` 知识缺口，不渲染分节与引用卡片；HTTP 400（注入 Guardrails）以 `role="alert"` 展示后端 `error.message` 并保留输入。**智能录入**（`IntakePage`）：基于现有家庭输入描述 → `understand` → 最多两轮 `clarify`（每题选项按钮 `aria-pressed` + 自定义输入，全部作答才可提交）→ `ready` 展示约束草稿（过敏原成员名 + 中文标签、周预算、饮食模式、厨具、最长做饭时间、偏好、来源、未知过敏原 / 待补充字段）→ 点「确认并创建新家庭」才 `commit` 落库 `hx-*` →「去生成一周计划」切回家庭页并选中新家庭；`needs_form` 无确认按钮、不落库；切换视图与去生成计划后滚动回顶部，760px 以下页签换行、引用卡片单列；`api.ts` 错误解析优先读后端 `{error:{message}}`。
- G12（P1 评测）：RAG 消融 `g12_ablation`（5 配置 ×100 题，2026-12-16 医疗邻域收紧后重跑）——评测专用开关 `GuidelineIndex(enable_lexical/enable_rerank)` 与 `RagPipelineOptions(verify_citations=False)`，默认生产行为不变；`full` 可回答 68/70=97.14%、证据不足拒答 30/30=100%、最终 120/120 claims 支持、121/121 引用有效；`no_rag` 证据不足拒答 0/30、误答 28/30（另 2 条 error，共 7 条 JSON 解析 error）、可回答 claim 支持 43/73=58.9%；`no_lexical` 66/70、`no_rerank` 67/70、hit@1 92.86%，不夸大为大幅增益；`no_citation_verification` 保留 1 条无支持 claim 与 2 条无效引用（claim 支持 122/123=99.19%、引用准确 124/126=98.41%）。LLM Judge：`JudgeService` 五维（clarity/actionability/evidence_support/conciseness/no_hallucination）1–5 分，`JUDGE_RUBRIC_VERSION=p1-judge-rubric-v1`、`JUDGE_PROMPT_VERSION=p1-judge-v2`（修正首版示例分数锚定为 1 导致 25/49 样本全 1 的问题），写 `ai_runs.kind="judge"`；50 份 full 样本 50/50 评分成功，overall mean 3.94（各维均值 clarity 3.64 / actionability 3.58 / evidence_support 4.44 / conciseness 3.72 / no_hallucination 4.32，分数均在 3–5）；`g12_calibrate` 实现 Spearman + bootstrap 2000 次 95% CI + 阈值 0.70 + 分歧 >1 分标记，因无真实人工评分，`judge_calibration.json` 状态为 `awaiting_human_ratings`（Spearman/CI/passed 均为 null），已生成 50 行空白 `human_ratings_template.csv`；**未伪造人工评分，不宣称相关性 ≥0.70**。AI 模拟评分占位：`g12_simulate_raters` 用 3 个 AI 模拟评审角色（`sim-ai-rater-1/2/3`，temperature 0.2/0.5/0.8，prompt `p1-sim-rater-v1`）对 50 份样本评 150 条（0 失败，note 带 `[AI-simulated; NOT a human rating]`）；`g12_calibrate --ratings-kind simulated` 生成 `judge_calibration_simulated.json`：`status=simulated_ai_ratings`、`is_real_human_calibration=false`、`passed=null`，overall Spearman 0.6128（95% CI 0.3656–0.7930，`simulated_above_threshold=false`），五维 0.2956–0.5996，分歧 >1 分样本 6 个；human 模式检测到 `sim-ai-rater-` 前缀直接拒绝，防止冒充人工校准。

- G13（P1 评测增强）：新增 `g13_stability` 对同一份 G10 手写 100 题按「模型 × 重复次数」运行并聚合：`qwen2.5:7b`（基线）与 `qwen2.5:3b` 各 3 次重复（6 次运行 / 600 条逐题记录，本机 Ollama + `bge-m3`）。`failures=[]`、每次 `errors=0`；两模型 3 次重复逐题状态一致（`stable_pct=100%`、`flaky_cases=[]`）。7b 可回答答出 68/70=97.14%（std 0）、证据不足拒答 30/30=100%；3b 可回答答出 23/70=32.86%（std 0）、误拒 67.14%、证据不足拒答 30/30=100%。两者最终 claim 支持 / 引用准确均 100%（校验后口径），但未校验原始 claim 支持 7b 99.18±0.01 vs 3b 94.72±0.72、原始引用有效 97.87±0.47 vs 93.43±0.73；延迟 P50 2653.33±62.13 vs 1072.00±5.29 ms、P95 4800.67±93.13 vs 3356.00±315.98 ms。**3b 更小更快但误拒高，不作为默认模型；题目仍为手写合成 100 题（非真实用户语料），仅描述性统计、不宣称显著。**

- G14（P1 偏好记忆，后端）：`preference_contracts.py` 定义 `PreferenceWeights`（默认 like +1.0 / dislike −1.0 / too_troublesome −0.5，边界 `[-2,2]`）、`FeedbackRequest`（仅 `recipe_id` + 枚举 `signal`，`extra="forbid"` 拒绝自由文本/敏感属性夹带）、`FeedbackEvent`、`PreferenceProfile`（`schema_version=p1-pref-v1`、`source=explicit_feedback`、`sensitive_inference=false`、`signal_counts`、`total_events`、`recipe_weights`、`signal_weights`）。`PreferenceService` 按 `(created_at,id)` 每菜谱取最新事件生效，变更 revision+1，清空删除事件与快照并归零；`SqlAlchemyPreferenceRepository` 同事务写 `feedback_events` + `preference_profiles`（迁移 0006，SQLite/Postgres JSON/JSONB），并修复 SQLite 读回 naive datetime 的比较问题。API：`POST/GET /api/v1/households/{id}/feedback`、`DELETE .../feedback/{event_id}`、`GET/DELETE .../preference-profile`。计划：`Plan.preference_revision` 可选；`PlanningService` 把档案权重传给 CP-SAT 软目标 `sum(var * -round(weight * preference_unit_cents))`（默认单位 50 分，可配环境变量），空档案时目标与既有行为一致；偏好只影响可替换排序，不改变预算/过敏原/营养/库存/独立 Verifier 硬约束（生成与重计划均生效）。fixture 评测（默认 22 菜谱 ×3 家庭 ×4 场景 = 12 条）：3/3 无偏好基线 `preference_revision=null` 且通过；12/12 偏好后计划 Verifier/预算通过、revision 一致；`like` 基线未出现菜谱 `beef_tomato` 3/3 进入（0→4/4/3）；`dislike` 最高频菜谱 2/3 降至 0（h1 `yogurt_apple_bowl` 7→0、h2 `potato_rice` 7→0），h3 `noodle_vegetable` 7→7（4s 单 worker `feasible`，未证明最优）；`too_troublesome` 同样 2/3 降至 0；清空后 3/3 下一周计划 `preference_revision=null`。**fixture 成本为 0，属合成单信号探针，非真实用户语料/实验；不做显著性宣称。**

- G15（P1 家庭只读共享链接，后端，FR-H-16 链接部分）：`share_contracts.py` 定义 `ShareLinkCreateRequest`（`expires_in_days` 1–90 默认 7，`extra="forbid"`）、内部 `ShareLink`、`ShareLinkSummary`（`status=active/expired/revoked`）、`ShareLinkCreated`（`link`+一次性 `token`+`public_path`）、公开 `SharedPlanView` 字段白名单。`PlanShareService` 用 `secrets.token_urlsafe(32)` 生成 token，DB 只存 SHA-256 `token_hash`（`plan_share_links` 唯一索引，迁移 0007）；公开 `GET /api/v1/shared/plans/{token}` 仅返回菜名/份数/成本/采购清单/到期时间（17 键白名单，0 PII 字段与值），不暴露 household/member/allergies/budget/plan/share/token；撤销立即失效且幂等，跨家庭撤销 404 且无副作用；未知/撤销/过期/悬空引用统一 404 `share link unavailable`；响应头 no-store + no-referrer + nosniff + noindex/nofollow。API：`POST/GET /api/v1/plans/{plan_id}/share-links`、`DELETE /api/v1/households/{household_id}/share-links/{share_id}`、`GET /api/v1/shared/plans/{token}`。安全探针（真实 FastAPI + SQLite，fixture h1 一周计划；过期用注入时钟）：8/8 场景通过（默认 TTL/active、仅存 hash 且 DB 无原始 token、link/列表无 token、公开去 PII 白名单、安全头、跨家庭撤销被拒且仍 active、撤销后公开 404 与未知 token 响应体相同、到期瞬间拒绝且列表 expired）。**合成 fixture 安全探针，非真实用户分享统计；项目无账号鉴权，token 在 URL path，访问日志脱敏未验证；未做前端分享入口；PDF 导出已在 G17 补齐（owner + 共享令牌）。**

- G16（P1 MCP 工具服务，FastMCP stdio）：官方 `mcp` SDK 1.30.0（`pyproject` `api` extra 声明 `mcp>=1.30,<2`），`python -m shiheng.ai.tools.server` / `shiheng-mcp` 以 stdio 暴露**恰好 5 个窄工具**：`list_households`（脱敏家庭摘要，不含成员姓名/过敏原/库存明细）、`search_recipes`（关键词/餐段/菜系/耗时/排除过敏原与 ID，确定性排序）、`list_plans`（家庭计划摘要）、`generate_plan`（经 `PlanningService` 调 CP-SAT + 独立 Verifier 后落库，自动应用显式偏好记忆）、`replan_plan`（预算/追加过敏原/库存/冻结天重规划，生成新版本并校验后落库）。每次已执行工具调用追加一条 `mcp_tool_calls` 审计（迁移 0008：tool_name/arguments/status/error_code/latency_ms/result_summary/created_at），`NOT_FOUND` 等领域错误与 `VALIDATION_ERROR` 参数拒绝也写 error 审计且不写计划；未知工具（如 `execute_sql`）被协议面拒绝且不记已执行审计。协议/审计探针（`g16_mcp_eval`，fixture 22 菜谱 ×3 家庭，临时 SQLite；内存 FastMCP 客户端 + 真实 stdio 子进程）：**12/12 场景通过** —— 工具清单恰好 5、描述/对象 schema 完整、家庭摘要脱敏、菜谱过滤确定性、`generate_plan` 应用偏好 revision=1 且持久化、`list_plans` 可见、`replan_plan` 生成 version=2 并持久化、schema/领域拒绝无计划写入且审计 error、未知工具拒绝不审计、7/7 已执行调用全部持久化审计（5 ok / 2 error）且新运行时实例读回、stdio 子进程 5 工具 + 2 审计行。**合成 fixture 协议/审计探针，非真实 MCP 宿主集成或真实用户统计；无账号鉴权，stdio 依赖本地宿主信任；HTTP/SSE 生产硬化、远程鉴权/限流、审计保留脱敏策略未验证；迁移 0008 仅真实 Alembic SQLite 验证，未重建 Postgres 活栈；`generate_plan`/`replan_plan` 会落库写计划，工具面不是只读服务。**

- G17（P1 家庭计划 PDF 导出，FR-H-16 PDF 部分，后端）：`application/export_contracts.py`（`PDF_MEDIA_TYPE=application/pdf`、`PDF_SCHEMA_VERSION=p1-plan-pdf-v1`、`ExportedDocument`、ASCII 安全文件名清洗）、`application/plan_pdf.py`（ReportLab A4 打印版：标题/元信息、一周菜单表、采购清单表、预算/成本汇总、页脚页码、医疗免责声明；中文用内置 `STSong-Light` CID 字体，动态文本 XML 转义）、`application/plan_export.py`（只读 `PlanExportService`，不写库、无新迁移）。API：`GET /api/v1/plans/{plan_id}/export.pdf`（owner 视图：家庭名/预算/计划编号/版本/状态/偏好版本/父计划 + 菜单与采购清单；`Content-Disposition: attachment; filename="shiheng-plan-{safe_id}-v{version}.pdf"`；`Cache-Control: private, no-store` + `Pragma: no-cache` + `Referrer-Policy: no-referrer` + `X-Content-Type-Options: nosniff` + `X-Robots-Tag: noindex, nofollow`；未知计划 404 JSON）与 `GET /api/v1/shared/plans/{token}/export.pdf`（仅用 G15 `SharedPlanView` 白名单渲染，不含 household/member/allergy/budget/plan id/token；静态文件名 `shiheng-shared-plan.pdf`；公开安全头 `no-store/no-referrer/nosniff/noindex`；撤销/过期/未知 token 统一 404 `share link unavailable`）。`pyproject`：`reportlab>=4.2,<5` 写入 `api` extra，`pypdf>=5,<7` 写入 `dev` extra。证据 `g17_pdf_eval`（真实 FastAPI + SQLite，fixture 22 菜谱 ×3 家庭，h1 计划，pypdf 解析；无 LLM）：**10/10 场景通过**——owner PDF 200/安全文件名/响应头/3 页全 A4/元数据；家庭与预算、计划编号/版本/状态、7 天标签、当次全部菜名（18/18）与采购项（23/23）、总成本/采购合计/免责声明完整；二次导出逐页文本一致且 DB 行数不变；未知计划 404 JSON `NOT_FOUND`；重规划导出 `...-v2.pdf` 且含 `版本：v2`/`父计划：base`；OpenAPI 列出两条 export 路径且既有计划详情 200；共享 PDF 静态文件名/安全头/3 页 A4；共享视图公开菜谱/采购/到期时间完整且禁止标记 0、原始 plan_id/token/share_id 字节 0；撤销与未知 token 404 JSON 完全一致；注入时钟到期瞬间与未知 token 统一 `NotFoundError("share link unavailable")`。**合成 fixture 探针，非真实用户分享统计；PDF 验收为结构与 pypdf 文本提取，未做视觉渲染/实体打印/PDF-A/无障碍标签验证；STSong-Light 为未嵌入 CID 字体，依赖阅读器 CJK 字体支持；owner PDF 按设计包含家庭名与预算；公开 PDF 只渲染 G15 白名单；项目无账号鉴权，token 仍在 URL path；未加前端下载按钮；FR-C-13 食堂菜单/成本/营养 PDF 已由 G18 补齐。**

- G18（P1 食堂报告 PDF 导出，FR-C-13，后端）：`application/pdf_layout.py` 抽取 G17 的 A4 布局/样式/表格/页脚/字体/元数据 helper（`STSong-Light` CID 字体、动态文本 XML 转义，`plan_pdf.py` 改为复用且输出不变）；`application/canteen_report_pdf.py` 生成 A4 打印版（`p1-canteen-report-pdf-v1`，无当前时间戳）：`ok` 报告包含元信息（食堂/报告编号/状态/版本/数据版本/合成数据/求解状态与耗时/创建时间/目标函数值/违规数/一致性）、报告摘要（全部 17 字段）、28 天菜单表（天/餐次/餐段/菜品/菜系/份数/单份成本/过敏原）、营养报告（每餐标准 27 项 + 84 餐次实际值矩阵 + 达标率 100% 与未达标明细）、成本报告（28 天当日总成本与三餐单份成本）、采购包装与浪费（19 项食材需求/包装/采购/浪费/成本）、产能与工时（84 行）、约束与一致性（违规项 + 6 项检查 + 免责声明）；非 `ok` 报告只渲染状态/违规/冲突诊断（冲突组与单约束放宽探针）/一致性，**不伪造菜单/成本/营养数字**；`CanteenReportExportService` 纯只读、不写库、无新迁移（最新仍 `0008`）。API：`GET /api/v1/canteen-reports/{report_id}/export.pdf` → 200 `application/pdf`，`Content-Disposition: attachment; filename="shiheng-canteen-report-{safe_id}.pdf"`，`Cache-Control: private, no-store` + `Pragma: no-cache` + `Referrer-Policy: no-referrer` + `X-Content-Type-Options: nosniff` + `X-Robots-Tag: noindex, nofollow`；未知报告 404 JSON `NOT_FOUND` `unknown canteen report: ...`（与报告详情接口错误体一致，非 PDF）。证据 `g18_canteen_pdf_eval`（真实 FastAPI + SQLite，内置 canteen-800 fixture，pypdf 解析；无 LLM）：**10/10 场景通过**——合约/11 页全 A4/响应头/元数据；13 个元信息 token 与 16 对摘要值覆盖全部 17 字段；28 天与当次全部唯一菜名（34/34）；756 项营养检查/84 餐次行/9 项营养标准且 `9/9`×84；成本与 19/19 包装项；84 行产能 + 6/6 一致性检查；二次导出逐页文本一致且 DB 行/载荷不变；未知报告 404 JSON 与详情一致且 DB 不变；OpenAPI 导出路由与既有 canteen/report/history 路由正常；持久化合成的 `infeasible` 报告导出冲突诊断，禁止菜单/成本/营养标记命中 0、DB 不变且 JSON 仍 `infeasible`。**合成 fixture 探针，非真实食堂运营统计；PDF 验收为结构与 pypdf 文本提取，未做视觉渲染/实体打印/PDF-A/无障碍标签验证；STSong-Light 为未嵌入 CID 字体，依赖阅读器 CJK 字体支持；不可行报告 PDF 场景使用持久化合成冲突报告（求解器冲突路径见 G7）；项目无账号鉴权，按 report_id 资源作用域；未加前端下载/打印按钮；未重建 Postgres 活栈（无新迁移）。**

- G19（P1 食堂报告调整/重算，FR-C-12，后端）：`canteen/adjustments.py` 定义冻结请求契约 `CanteenRecalculationRequest`（`extra="forbid"`，至少一项调整）：`budget`（总预算/每餐每人预算，>0 且上限保护）、`standards`（按餐次+营养项替换窗口，至少一界、min<max、拒绝重复）、`capacities`（餐次产能部分更新：每小时份数/可用工时/用工人数，>0、拒绝重复餐次）、`dish_swaps`（day/meal/`from_dish_id`/`to_dish_id`，拒绝同餐次重复、from=to）。重算从父报告 `parameters` 快照（旧 v1 无快照回退当前 catalog 快照）应用本次 delta，生成新 `CanteenParameterSnapshot`；标准被覆盖时 version 追加 `+recalc-v{next_version}`；`AppliedAdjustment` 记录 budget/standard/capacity/dish_swap 的 before/after 与中文摘要。换菜在 CP-SAT 中加硬约束 `to=1`、`from=0`，其余 28 天仍全局重解；独立校验器新增 `DISH_SWAP_NOT_APPLIED` 校验（to 必须出现、from 必须移除），服务层校验同餐次可用/同 slot/设备满足/from 在基线菜单/to 不在该餐菜单/day 不超周期，换菜不可行时冲突诊断 probe 保留同一组 `dish_swaps`。版本化为不可变 DAG 分支语义：`version = parent.version + 1`、`parent_report_id = parent.id`，同父兄弟各有独立 report id，不修改父报告；只允许 `ok`+`consistent`+`summary` 非空且 `data_version` 匹配当前 catalog 的基线重算，不可行重算落 `infeasible` 冲突报告（无菜单/摘要，记录调整与冲突组）。持久化：迁移 `0009_canteen_report_versions.py` 在 `canteen_reports` 增加 `version`（默认 1）与 `parent_report_id`（索引），旧 payload 读取兼容默认值。异步任务 `CanteenTaskView` 新增 `kind: generate|recalculate` 与 `source_report_id`，`CanteenTaskManager.retry` 对 recalculate 复用原 `source_report_id` + 原请求；API `POST /api/v1/canteen-reports/{report_id}/recalculate` 同步校验后 202 入队（未知报告 404 `NOT_FOUND`、非法基线/换菜 422 `VALIDATION_ERROR`、请求体非法 422 FastAPI detail），轮询 `GET /api/v1/canteen-tasks/{task_id}`。PDF 元信息增加 `修订版本：v{n}` 与 `父报告：{id}`，报告有 `adjustments` 时渲染 `调整记录` 表（summary XML 转义），非 ok 报告也插入但保持无菜单/成本/营养数字。证据 `g19_canteen_recalc_eval`（真实 FastAPI + SQLite，内置 canteen-800 fixture，pypdf 解析；无 LLM）：**10/10 场景通过**——基线 v1 参数快照（380000/3 餐/27 标准/3 产能）；预算 36 万重算出 v2（总预算 36,000,000 cents、1 条预算调整、父报告不变）；午餐能量窗口收紧 [800,985]（实际 802.47–979.55，标准版本 `2026.12+recalc-v2`）；午餐用工 10→5（28 行产能工时 600 分钟）；换菜 `c_ld_tofu_broccoli → c_ld_spinach_egg`（新菜单含 to 不含 from、参数与基线一致）；v2→v3 链继承预算 36 万并仅记 1 条产能调整；预算 1.00 重算落 infeasible v2（`conflict_groups=["cost"]`、无菜单、记录调整）；8 条拒绝路径（404 + 5 个非法请求体 422 + 非法换菜 422 + 非 ok 基线 422）后 DB 行/载荷哈希与历史不变；PDF 基线 `修订版本：v1` 无调整记录、v2 `修订版本：v2`/父报告/调整记录/预算 delta 且导出只读；OpenAPI 列重算路由 202、历史 7 份报告版本/父链正确、任务详情保留 kind/source。**合成 canteen-800 fixture 探针，非真实食堂运营数据或用户统计；验证为真实 FastAPI+SQLite API/状态断言与 pypdf 文本提取，未做前端 UI、浏览器流程、视觉渲染/实体打印/PDF-A/无障碍标签；版本为 DAG 分支语义而非全局单调版本；异步任务为进程内 ThreadPoolExecutor 非持久队列，取消/重试为进程内语义；迁移 0009 仅真实 Alembic SQLite upgrade/downgrade 验证，未重建 Postgres 活栈；无账号鉴权按 report_id 资源作用域；PDF 仍用未嵌入 `STSong-Light` CID 字体；FR-C-11 发布/锁定/克隆由 G20 补齐。**

- G20（P1 食堂报告发布/锁定/克隆，FR-C-11，后端）：`canteen/release.py` 定义冻结请求契约 `CanteenPublishRequest`（`note` 可选，≤200 字，前后空白 strip 后空串归 None，`extra="forbid"`）；`CanteenReport`/`CanteenReportSummary` 新增 `published_at`（UTC）、`locked`、`publication_note`。发布即锁定：`POST /api/v1/canteen-reports/{report_id}/publish`（请求体可省略）仅允许 `ok`+`consistent`+`summary` 非空报告，成功 200 返回更新后报告；已锁定再次发布 422 `VALIDATION_ERROR`（already locked），未知报告 404 `NOT_FOUND`，不可行/不一致/未知报告 422 `VALIDATION_ERROR`（only consistent ok canteen reports can be published）；无解锁接口。锁定后不可改：`CanteenReportService.prepare_recalculation` 对锁定报告同步抛 422（locked and cannot be recalculated; clone it to a new version first），`recalculate` 执行前再次复查锁定覆盖“准备后发布”竞态，任务 `start_recalculation`/`retry` 复用同一校验且不新增任务/报告。克隆新版本：`POST /api/v1/canteen-reports/{report_id}/clone`（201）从任意一致 `ok` 报告复制生成未锁定新报告（`version=source.version+1`、`parent_report_id=source.id`、`adjustments=[]`、`parameters` 深拷贝、`published_at=null`、`locked=false`、`publication_note=null`，其余菜单/摘要/校验/冲突字段原样快照，源报告不变）；克隆可继续重算（v3）或再次克隆/发布，版本仍为不可变 DAG 分支语义。持久化：`CanteenReportRow` 新增 `published_at`/`publication_note` 两列，迁移 `0010_canteen_report_publication.py`（`down_revision=0009`）；仓储 `publish` 用条件 `UPDATE ... WHERE id=? AND published_at IS NULL` 原子只写一次列、**不改 payload 字节**，读取时把列值投影为 `locked/published_at/publication_note` 并规范 SQLite naive datetime 为 UTC aware。PDF 元信息新增发布行：未发布 `发布状态：未发布（草稿）`；已发布 `发布状态：已发布并锁定    发布时间：{UTC}`，有备注再渲染 `发布备注：{note}`（XML 转义）。证据 `g20_canteen_release_eval`（真实 FastAPI + SQLite，内置 canteen-800 fixture，pypdf 解析；无 LLM）：**10/10 场景通过**——基线未锁定草稿（v1、预算 38,000,000 cents、380000.00、locked=false/时间/备注 null）；发布 base 200（UTC 时间、备注 trim、持久化列写入、payload 字节不变、GET/历史一致）；草稿 PDF `未发布（草稿）`、锁定 PDF 11 页全 A4 含 `已发布并锁定`/`发布时间`/`发布备注：复核<通过>&归档` 且重复导出逐页文本一致；重复发布/锁定重算 422 且历史/DB 不变；克隆锁定 base 201 得 v2 未锁定/父=base/adjustments=[]/菜单摘要参数一致且源不变；克隆重算预算 36 万得 v3 ok/父=clone/36,000,000 cents、锁定 base 仍 38,000,000 cents；第二次克隆得另一个独立 v2 兄弟分支；8 条拒绝路径（未知 publish/clone 404、非法 body/超长备注 422、不可行 publish/clone 422、锁定重算 422、重复发布 422）后 DB 行/载荷/历史不变；克隆 PDF 草稿且单独发布克隆不影响锁定 base/v3/兄弟；OpenAPI 列 publish 200、clone 201、`CanteenPublishRequest.note`、报告/摘要发布字段，历史 5 份报告版本/父链/锁定状态正确，任务/报告/食堂路由正常。**合成 canteen-800 fixture 探针，非真实食堂运营数据或用户统计；验证为真实 FastAPI+SQLite API/状态断言与 pypdf 文本提取，前端入口已由 G21 补齐；视觉 PDF 渲染/实体打印/PDF-A/无障碍标签未做；发布锁定不可逆（无解锁接口）、同父克隆共享版本号属 DAG 分支语义而非全局单调版本；异步任务仍为进程内 ThreadPoolExecutor 非持久队列；迁移 0010 仅真实 Alembic SQLite upgrade/downgrade 验证，未重建 Postgres 活栈；无账号鉴权按 report_id 资源作用域；PDF 仍用未嵌入 `STSong-Light` CID 字体。**

- G21（P1 食堂报告前端增强）：`web/src/types.ts` 扩展 `CanteenReport`/`CanteenReportSummary`/`CanteenTaskView` 的 G19/G20 字段（version/父链/locked/published_at/publication_note/adjustments/parameters 快照、任务 kind/source_report_id），`web/src/api.ts` 新增 `downloadCanteenReportPdf`（`Accept: application/pdf`、blob + `Content-Disposition` 文件名、失败解析 JSON `error.message`）、`recalculateCanteenReport`、`publishCanteenReport`（备注 trim，空则发送 `{}`）、`cloneCanteenReport`。`web/src/components/CanteenReportPage.tsx` 保持旧 P0 报告只读视图/关键字兼容并新增：报告工具栏展示修订号、父报告可点击回链、调整项数、草稿/已发布并锁定状态、发布时间与备注；`下载 PDF`、`打印当前视图`（`@media print` A4 打印 CSS：隐藏顶栏/历史/动作区/tabs/面板，菜单 2 列，day-card/table row 尽量不跨页）；`发布并锁定` 备注可选（≤200 字）确认面板，成功后原地更新为锁定状态、隐藏重算与发布入口、仅保留克隆并提示“已锁定：如需调整，请先克隆为新版本”；`克隆为新版本` 后自动切到未锁定新版本并回显父链；`调整并重算` 面板提供总预算（元）与午餐可用工时（小时）两项输入（至少一项、金额最多两位小数且 >0 ≤1e9、工时 >0 ≤24、构造 `budget.total_budget_cny` / `capacities[{meal_type:"lunch",available_hours}]`），202 入队后轮询任务成功自动切到新版本（不可行报告切冲突诊断）、失败保留输入与错误提示；历史列表显示 `v{version}`、草稿/已发布 badge 与父报告短 id。异步上下文归属：任务记录来源报告与 kind，切换历史不取消任务但旧任务完成只刷新历史、不劫持当前选择/通知/错误；发布/克隆/重算/生成等写动作互斥，PDF 下载独立 pending，取消任务可用；动作失败按目标报告作用域显示并支持原地重试。前端测试 `CanteenReportPage.test.tsx` 扩展至 5 个用例（新增 4 个：PDF 下载 + 备注 trim 发布锁定、锁定克隆 + 本地校验 + 重算 payload 与任务切换、跨报告任务不劫持、发布 422 失败保留备注重试）；全前端 6 files / 19 tests passed、`npm run build` 通过；本地 Edge + 临时 SQLite 后端 + Vite 活栈跑通 `web/e2e/canteen.spec.ts` 3 passed（新增 PDF 真实下载校验 `%PDF` 头 + 发布锁定 + 克隆 v2 + 预算 360000/午餐工时 9 重算 v3 全流程，原生成/营养/一致性/历史与 390×844 窄屏用例保持通过）；视觉抽查 1440×900 与 390×844 无横向溢出，打印媒体实测顶栏/历史/动作/tabs 隐藏、菜单 2 列。**合成 fixture 前端界面，后端零改动（不新增 API/迁移/评测证据）；浏览器打印 CSS 只做 Chromium 打印媒体与整页截图抽查，未做实体打印机/跨浏览器打印/PDF-A/无障碍审计；360000 元与 9 小时重算成功结果来自合成 canteen-800 fixture；页面仍明确标注合成数据，不写真实食堂降本或生产级发布审批。**

- G22（P1 食堂基线对比与价格敏感性，FR-C-14 / FR-E-12，后端）：`canteen/baseline.py` 新增确定性 7 天循环规则基线 `build_rule_baseline_draft(catalog)`（`BASELINE_SOLVER="rule-cyclic-7day-v1"`，不导入 CP-SAT、不做成本优化）：每餐仅枚举最小菜品数（早 3/午 4/晚 3）且满足餐规则、必需餐段、每餐预算、产能/工时、设备与 27 项营养窗口的组合；按菜品 id 字典序与固定轮换基数 `(37,41,43,47,53)` 构造模板并重复覆盖 28 天，逐餐保证每周同菜 ≤3、纯菜系连续 ≤3、全周期成本不超预算；输出固定 id/日期/时间保证两次构建 entries/objective 一致。`canteen/comparison.py` 新增 `PriceShock`/`PRICE_SHOCKS`（5 个确定性冲击：全品类 +5%/-5%、蛋白 +10%、蔬菜 +10%、谷物 +10%）、`shocked_menu_cost_cents`（按配方克重与冲击价格重算每份菜 millicents 再按份数汇总，不重求解）、`compare_drafts`、`report_to_draft`、`compare_report_with_baseline`；模型 `MenuCostProfile`、`FairnessView`（10 项公平检查）、`PriceSensitivityRow`、`CanteenBaselineComparison`（含 delta/savings、敏感性 min/max、caveats）。`CanteenReport` 新增 `objective_mode: "feasible" | "cost" = "feasible"`；`build_canteen_report` 与重算/冲突报告同步写入；`POST /api/v1/canteens/{id}/reports?objective=feasible|cost` 新增 query（默认 feasible 保持旧行为，cost 用 CP-SAT 成本目标并受 Settings `default_time_limit_s` 限制）；`CanteenTaskManager.start(..., minimize_cost=False)` 记录标志、重试复用，默认分支保持旧 `FakeService.generate` 签名兼容；`api/main.py` 修复创建 `CanteenReportService` 未传 `default_time_limit_s`/`solver_workers` 导致 API 时限配置被忽略的问题。`CanteenReportService.compare_with_baseline(report_id)` 与只读 `GET /api/v1/canteen-reports/{report_id}/baseline-comparison` 独立验证 candidate/baseline 并核对报告菜单与 summary 一致；拒绝非 `ok/consistent/summary` 报告、canteen 不匹配、无菜单、参数与 fixture 快照不一致（如调预算重算报告）为 422 `VALIDATION_ERROR`，未知报告 404，且拒绝与查询均无写库副作用。评测 `g22_canteen_baseline_eval`（真实 FastAPI + 临时 SQLite）：**10/10 场景通过**——规则基线确定性（280 entries/32 唯一菜品/四周边界模板重复）、独立 verifier（0 违规/756 营养/84 成本/84 产能）、`objective=cost` 报告 `ok`+一致且 `objective_mode=cost`、公平对比（10 项 fairness 全 true、delta/savings 公式一致）、5 个价格冲击与独立重算一致且全行降幅 >0、GET 幂等只读、发布锁定后仍可对比、未知/不可行 404/422 无副作用、默认 feasible 兼容且调参报告 422、OpenAPI/历史 4 份报告字段齐全。当次实测：基线成本 35,926,272 cents；成本目标报告 32,058,736 cents（`solver_status=feasible`、5049ms）；delta 3,867,536、savings 10.7652%；敏感性 10.3453%–10.7652%。**合成 canteen-800 fixture 规则基线实验，非真实企业基线/人工菜单/现场实验；营养等价为双方通过同一套 756 项检查而非总量相同；5s CP-SAT 只到 `feasible` 未证明全局最优且数值可随硬件/线程预算/时限变化；价格敏感性只重算固定菜单不重优化；未做前端对比 UI；无新迁移（最新 0010）。**

- G23（P1 食堂报告前端：成本目标生成 + 基线对比面板，纯前端）：`web/src/types.ts` 新增 `CanteenObjectiveMode`、`CanteenReport.objective_mode`、`MenuCostProfile`、`FairnessView`、`PriceSensitivityRow`、`CanteenBaselineComparison`；`web/src/api.ts` 新增 `startCanteenReport(canteenId, objective = "feasible")`（仅 `cost` 拼 `?objective=cost`，默认保持旧 URL）与只读 `canteenBaselineComparison(reportId)`（`GET /api/v1/canteen-reports/{report_id}/baseline-comparison`）。`web/src/components/CanteenReportPage.tsx` 顶部操作区新增「生成成本目标报告」按钮，沿用任务 202 轮询/取消/失败与写动作互斥，成本任务运行中文案「成本目标求解中…」，成功通知「成本目标报告生成完成，已载入新报告。」；报告工具栏新增「生成目标：可行解/成本最小化」行（cost 标注 CP-SAT 时限内可行解非全局最优、feasible 标注未启用成本目标仅作探索）与「成本目标/可行解」chip；报告正文新增「基线对比」tab（点击后才请求，loading `role="status"`、失败 `role="alert"` + 重试按钮、React Query key 按 `report.id` 隔离，切换报告后旧对比响应迟到不劫持当前报告）；成功展示候选/规则基线/成本差三卡片、10 项公平检查（10/10 通过）、5 行价格敏感性表（差额比例、营养不变/变化、横向滚动容器）、中文口径与边界列表及可展开接口原始 caveats。`web/src/styles.css` 新增对比面板样式与 `@media print` 行内卡片/公平项不跨页、表格解除滚动与最小宽度；修复窄屏 grid min-width 导致的页面横向溢出（`.baseline-comparison` `minmax(0,1fr)` + 表格滚动容器 `min-width: 0`）。测试：`CanteenReportPage.test.tsx` 新增 3 个用例（成本目标生成 → `?objective=cost` → 基线对比展示；feasible 警告 + 对比 422 错误重试恢复；旧报告对比迟到不劫持当前报告），全前端 6 files / 22 tests passed、`npm run build` 成功；本地 Edge + 临时 SQLite uvicorn + Vite 活栈跑通 `web/e2e/canteen.spec.ts` 4 passed（原 3 个生成/PDF/发布/克隆/重算/窄屏用例保持，feasible 报告增加基线对比警告断言，新增成本目标生成 + 基线对比/敏感性/口径边界用例）；视觉抽查 1440×900 页面溢出 0、390×844 页面溢出 0（敏感性表容器内横向滚动）、print 媒体隐藏顶栏/历史/动作/tabs 且卡片 `break-inside: avoid`、表格 `min-width: 0`/`overflow: visible`。**纯前端改动，后端零改动、无新迁移/评测证据；合成 fixture 前端界面，后端仍为 G22 规则基线实验（5s CP-SAT 只到 `feasible`，数值随硬件/线程预算/时限变化，不写真实食堂降本/全局最优）；本地活栈为临时 SQLite + uvicorn + Vite（非 Docker compose），打印 CSS 仅 Chromium/Edge 媒体模拟，未做实体打印/跨浏览器/PDF-A/无障碍审计；对比仅对与当前 fixture 快照一致的报告可加载（调参重算报告显示后端 422 错误，不隐藏边界）。**
- G24（P1 公开资料校准 + 外部参考，离线确定性评测，无 LLM/无运行时网络）：`data/reference/g24_public_sources.json` 登记 8 个 2026-12-17 访问核验的公开来源（S01 湖北经济学院采购价公示 17 条、S02 屏山县发改局校园餐价格监测 14 条、S03 宁波江北区教育局学校食堂核准价 3 条、S04 嘉兴南湖学院教工食堂菜单 12 条、S05 湖北省住建厅机关食堂合同 4 条、S06 北京海淀实验小学带量食谱 4 类、S07 博山区中小学带量食谱 6 类、S08 湖南高校学生食堂管理意见 65% 食材占比）。`src/shiheng/evaluation/g24_public_reference_eval.py` 用 Pydantic `extra="forbid"` 校验来源/观测，`cny_per_jin`/`cny_per_500g` ×2、`cny_per_package` 按 `amount/package_kg` 归一化为 CNY/kg；按 `fixture_food_id` 汇总公开 min/max 并与 fixture 价格比较（`factor_low=fixture/public_max`、`factor_high=fixture/public_min`、0.5–3.0 数量级检查）；菜单售价与 fixture 单菜食材成本并列但不判定；fixture 预算换算人均日 16.96 CNY、餐标合计 17.50 CNY、65% 政策口径隐含营业额下限 26.10/26.92 CNY；fixture 每菜类别克重与公开带量食谱比较重叠（5/6，`tofu` 80–140g vs 公开 50g 不重叠如实保留）。CLI `python -m shiheng.evaluation.g24_public_reference_eval --out-dir eval/reports/g24` 输出 `summary.json`（16/16 食材在 0.5–3.0 倍内，factor 0.8333–2.7778，`passed=true`）、`food_price_comparisons.csv`、`manifest.json`（输入/输出 sha256 与 bytes）。**不修改 `data/canteen`/`data/fixtures` 或 G22/G23 接口/数字；公开资料来自不同地区/日期/部位/加工形态与人群（小学/初中 vs 成人企业食堂），仅作合成 canteen-800 fixture 的外部量级参考，不是真实企业采购/经营基线，不写真实食堂降本/全局最优/真实企业基线；`flour→noodles`、整鸡→`chicken_breast`、纯瘦猪肉→`pork_loin` 为近似映射已标注；65% 为高校学生食堂基本大伙政策非企业法定标准；离线核验为访问时点摘录，未做运行时联网/全量 OCR；无新迁移（最新 0010），未重建 Postgres 活栈。**
- G25（P1 FR-H-06 库存拍照多模态确认闭环，后端 + 前端）：`ai/vision_contracts.py` 定义冻结契约 `InventoryPhotoUpload`（filename 1–200、MIME 仅 `image/jpeg|png|webp`、base64 1–8MB、`extra="forbid"`）、`VisionExtraction`/`VisionItem`（≤20 项、food_id 1–64、grams >0 ≤5000、confidence 0–1）、`InventoryDraftItem`、`InventoryPhotoDraft`（`status=awaiting_confirmation|confirmed|discarded`、`schema_version=p1-vision-v1`、`prompt_version=vision-inventory-v1`、`confidence_threshold=0.75`、只存 `image_sha256/image_mime/image_bytes` 不存原图）、`ConfirmInventoryPhotoRequest`/`ConfirmInventoryItem`（克重/保质期 0–365 天/`acknowledge_low_confidence`）、`InventoryLotRecord`。`ai/ports.py` 新增 `VisionResponse`/`VisionClient`；`ai/ollama.py` 新增 `OpenAICompatibleVisionClient`（`/chat/completions` 的 `image_url` data URL，默认 `http://localhost:11434/v1` + `qwen2.5vl:7b`，provider `openai_compatible`，非 200/非法负载/httpx 异常统一 `AIUnavailableError` 503；支持 `SHIHENG_VISION_API_KEY` 与 `SHIHENG_VISION_DISABLE_THINKING` 关闭 Nemotron 思考输出；自动测试为 mocked transport；2026-12-17 使用本机既有 key 真实调用 NVIDIA 免费 API 验证 Nemotron 3 Nano Omni（AI 生成测试图经真实 FastAPI `analyze` 201，4.45s，egg 100g@0.95、rice 500g@0.9；同一 key `/v1/models` 返回 33 个模型，`qwen/qwen4-35b-a3b` 200，`google/gemma-3-12b-it`、`nvidia/cosmos-reason2-8b` 404 `Not found for account`））；`ai/fake.py` 新增脚本化 `FakeVisionClient`。`ai/vision.py` 的 `InventoryPhotoService`：严格 base64 解码 + 大小/魔数守卫（失败 422 且不调用视觉、不写库）；prompt 绑定全部 25 个 catalog foods；未知 food_id/重复合并后总量 >5000 拒绝且不写草稿/运行；重复项 grams 求和、confidence 取最小，合并后按阈值判定 `requires_confirmation`；`analyze` 成功写 `inventory_photo_drafts`（待确认）再写 `ai_runs.kind="vision"`（`plan_id=null`）；`confirm` 低置信度未逐项确认返回 422 + `food_ids`，用户改选其他食材按人工修正放行，未知食材 404，已 resolved 409；成功后在仓储单事务写 `inventory_lots` + 更新草稿状态，再追加内存 Catalog 家庭库存；`discard` 对已放弃幂等、对已确认 409；启动 `load_persisted_inventory` 按 household 幂等加载已确认批次的库存（跳过不存在家庭）。迁移 `0011_inventory_photos.py`（`down_revision=0010`）新增 `inventory_photo_drafts` 与 `inventory_lots` 两表及索引；`SqlAlchemyInventoryPhotoRepository` 适配 SQLite/Postgres JSON/JSONB；`ConflictError` 映射 409。API：`POST /api/v1/households/{id}/inventory-photos/analyze`（201）、`GET .../inventory-photos`、`GET .../inventory-photos/{draft_id}`、`POST .../{draft_id}/confirm`（200 `draft` + `added_lots`）、`POST .../{draft_id}/discard`（200）；`create_app(..., vision=...)` 支持注入测试 `VisionClient`，配置新增 `SHIHENG_VISION_BASE_URL/MODEL/TIMEOUT_S/API_KEY/DISABLE_THINKING/CONFIDENCE_THRESHOLD/MAX_IMAGE_BYTES`（`create_app` 将 API key 与关闭思考开关传入默认视觉客户端）。前端：`web/src/components/InventoryPhotoPanel.tsx` 接入家庭页 `GroceryPanel` 之后，支持 JPG/PNG/WebP ≤5MB 选择与 base64 预览、识别中/失败重试同 payload、待确认草稿逐项勾选、低置信度逐项确认、克重/保质期编辑与本地校验、确认入库、放弃草稿、成功/错误提示、切换家庭时按 household/draft 隔离异步结果与文件读取；新增类型/API 方法/样式（沿用现有绿色/琥珀色变量、`focus-visible`、760px 响应式）。**验证（脚本化 `FakeVisionClient` / fixture，不代表真实视觉识别准确率）：单测 `test_vision.py` 11、适配器 `test_vision_client_adapter.py` 8（含 `Settings.from_env` 读取 NVIDIA API key/关闭思考，以及 Authorization 头与 `chat_template_kwargs={"enable_thinking": false}` 请求体）、API `test_inventory_photo_api.py` 10（新增默认 `create_app` 将 NVIDIA API key/模型/关闭思考传入视觉客户端并完成 analyze 的 mocked 集成；含未确认草稿不进入计划、确认 rice 800g 后计划库存 `stock_g=800/0<stock_used_g<=800/stock_left_g=800-stock_used_g/purchase_g<=before`（2s CP-SAT 选菜不同消费克重不同，CI 实测 748.4g；断言不变量而非固定菜单）、重启读回、跨家庭隔离、409/422 拒绝）、迁移 `test_inventory_photo_migrations.py` 1；默认后端 245 passed / 12 deselected、e2e-faults 4 passed、ruff 通过、mypy 123 文件 0 错；前端 `InventoryPhotoPanel.test.tsx` 7 passed、全量 7 files / 29 tests passed、`npm run build` 成功；本地 Edge + 临时 SQLite + Vite 活栈（临时 Playwright spec，不纳入仓库/CI）1 passed，1440×900 与 390×844 草稿态/确认后横向溢出 0，脚本化视觉响应 `rice 650g@0.6` + `egg 120g@0.9` 经低置信度确认后入库。边界：**自动测试与本地活栈均使用脚本化 FakeVisionClient；真实 NVIDIA API 仅用一张 AI 生成测试图做过连通/合同 smoke（Nemotron 3 Nano Omni 返回合规 JSON，4.45s，egg 100g@0.95/rice 500g@0.9），不等同于真实冰箱图识别质量或 FR-E-11 评测，不写准确率**（本机 Ollama 仅有 `bge-m3`/`qwen2.5:7b`，未拉取视觉模型）、**未实现 FR-E-11 图片评测**（50–100 张真实冰箱/食材图、食材 F1、数量 MAPE、人工修正率）；只保存图片 sha256/mime/字节数，不存原图/对象存储（G32 已在启用 MinIO 时持久化库存拍照原图并提供按家庭校验读取/弃稿清理；默认 `disabled` 仍不存原图，仅覆盖库存拍照草稿，不含评测图片/PDF 归档/保留策略/多副本/内容审核）；迁移 0011 仅 Alembic SQLite upgrade/downgrade 测试，未重建 Postgres 活栈；无账号鉴权按 `household_id` 资源作用域；不写真实视觉模型准确率或生产级拍照入库承诺。**

- G27（P1 家庭页反馈/导出/只读分享前端闭环，纯前端）：`web/src/types.ts` 对接 G14/G15/G17 既有后端契约（`FeedbackSignal`/`FeedbackEvent`/`PreferenceProfile`/`FeedbackResponse`、`ShareStatus`/`ShareLinkSummary`/`ShareLinkCreated`、`SharedPlanView` 等）；`web/src/api.ts` 新增 `downloadPlanPdf`、`downloadSharedPlanPdf`、`feedback`、`addFeedback`、`deleteFeedback`、`preferenceProfile`、`clearPreferenceProfile`、`planShareLinks`、`createPlanShareLink`、`revokeShareLink`、`sharedPlan`（均带 `/api/v1` 前缀，原有食堂 PDF 下载改用参数化兜底文件名）。`PreferencePanel.tsx`：查询 `GET /households/{id}/feedback` 与 `GET /households/{id}/preference-profile`，展示喜欢/不喜欢/太麻烦计数、档案修订号与总反馈数；对当前计划去重菜品提供三态反馈（`POST /households/{id}/feedback`，`signal` 仅 like/dislike/too_troublesome）；支持删除单条反馈（`DELETE /households/{id}/feedback/{eventId}`）与两步内联确认清空档案（`DELETE /households/{id}/preference-profile`）；`ShareExportPanel.tsx`：下载 owner 计划 PDF（`GET /plans/{planId}/export.pdf`），校验 1–90 整数天后创建只读分享链接（`POST /plans/{planId}/share-links`，一次性展示 token 并构造 `${origin}/shared/plans/{token}`，支持复制与手动复制提示），列出链接状态（有效/已过期/已撤销）并撤销（`DELETE /households/{householdId}/share-links/{shareId}`）。`SharedPlanPage.tsx` + `App.tsx`：独立公开只读路由 `/shared/plans/:token` 不渲染主应用 TopBar/Sidebar、不请求家庭数据，仅调用 `GET /shared/plans/{token}` 展示白名单菜单/采购摘要/版本/总成本/到期时间，支持公开 PDF 下载（`GET /shared/plans/{token}/export.pdf`），错误统一提示「分享链接不可用或已失效」不暴露后端区分；`share.ts`/`download.ts` 提供路径解析、标签/日期格式化与 Blob 下载。异步上下文按 household/plan key 与 mounted ref 隔离，反馈写动作互斥（进行中统一禁用并显示保存/删除/清空状态），分享创建与撤销互斥、PDF 下载独立 pending，失败保持可重试。`styles.css` 新增面板/反馈/分享/公开页响应式样式与 `focus-visible` 焦点环，并修复家庭页栅格在 1280/390 下被计划板 min-content 撑宽导致的页面横向溢出（`.workspace` 单列 `minmax(0,1fr)` + 子项 `min-width: 0`、窄屏 `.layout` 单列 `minmax(0,1fr)`）、移动端分享 URL 输入框被 `flex-basis` 撑高、公开页 1440 下 7 天卡片裁切（`.shared-plan-board` `minmax(120px,1fr)`）。验证：前端 12 files / 39 tests passed（新增 `share.test.ts` 2、`PreferencePanel.test.tsx` 3、`ShareExportPanel.test.tsx` 2、`SharedPlanPage.test.tsx` 2、`App.test.tsx` 1）、`npm run build` 成功；本地 Edge + 临时 SQLite uvicorn + Vite 活栈全量 E2E **10 passed / 3 spec**（新增 `family.spec.ts` G27 用例：反馈喜欢→删除→太麻烦→清空、owner PDF `%PDF-` 头、创建分享链接、独立公开页无 topbar/sidebar/当前计划且 7 天菜单与采购摘要可见、公开 PDF `%PDF-` 头、撤销后公开页显示不可用）；视觉量测 1440/1280/390 家庭页与 1440/1280/390 公开页 `document.scrollWidth == innerWidth`（溢出 0，计划板在容器内横向滚动），键盘 Tab 到反馈按钮 `outline: solid 3px`，截图抽查公开页与移动端布局正常。**纯前端改动，不改后端契约/迁移/评测口径，无新增 eval 归档；不写真实用户偏好学习效果或真实分享统计；异步动作互斥为客户端行为，项目仍无账号鉴权按资源 id 作用域；本地活栈为临时 SQLite + uvicorn + Vite（非 Docker compose），未做实体打印/跨浏览器/无障碍审计；验证只证明 UI 接入与既有 G14/G15/G17 后端合同闭环，不把合成 fixture 家庭偏好/分享链接当真实用户数据。** 代码/测试/样式提交 `731a843`，CI run `50066461851` 四 job 全绿（backend / frontend / e2e-live / ui-e2e）。

- G28（P1 视觉输出解析鲁棒性与未知食材过滤，G26 后续增强，后端 + 前端 + 独立评测）：`src/shiheng/ai/vision.py` 新增 `_parse_vision_json_object`（从首个 `{` 用 `JSONDecoder.raw_decode` 提取首个完整对象，容忍尾随额外 `}`、重复对象、markdown fence）与 `_close_truncated_json_object`（仅在字符串外括号栈可平衡时补缺失尾部闭合符，不改写字段/逗号/字符串），`parse_vision_extraction` 保持 `VisionExtraction`/`VisionItem` `extra="forbid"`、`grams (0,5000]`、`confidence [0,1]` 严格校验；新增共享 `aggregate_vision_extraction` 将 catalog 外 `food_id` 逐项忽略并返回排序去重 `unknown_food_ids`，全未知且无已知 catalog 食材仍拒绝整份输出且无草稿/AI run，空 `items` 仍允许空草稿，重复已知食材 grams 求和、confidence 最小、合并后 >5000g 拒绝；`InventoryPhotoDraft.unknown_food_ids` 默认 `[]`（旧 payload 兼容，无新迁移），`InventoryPhotoService.analyze` 写入草稿与 `AIRun.output`；前端 `InventoryPhotoPanel` 展示 `role="note"` 未知食材忽略提示；新增独立 `g28_vision_eval`（不改写 G26 报告）输出 `eval/reports/g28/{summary.json,predictions.csv,manifest.json}`，复用 G26 同一 100 张 Pexels 真实图与 NVIDIA 免费 API（`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`，关闭 thinking，单次无重试）实测 **ok 100 / schema_error 0 / unknown_food 0 / api_error 0**、忽略未知 7 例 21 项、micro Precision 0.7609 / Recall 0.9292 / F1 0.8367（TP105/FP33/FN8）、macro F1 0.7964、集合完全匹配 79/100=0.79、低置信度 1/138=0.0072、延迟 mean 3972.3ms / median 3810.5ms / P95 6112ms / max 8013ms；MAPE 保持 `not_evaluated/null`、人工修正率保持 `pending/null`；**单次采样且模型输出非确定性，G28 vs G26 差值不能当作纯解析收益，非企业现场准确率**；后端默认 261 passed / 12 deselected + e2e-faults 4 passed、ruff 通过、mypy 125 文件 0 错，前端 12 files / 40 tests passed + 构建成功；代码/证据提交 `8252dc3`、README `cf71721`，CI run `50073725818` 四 job 全绿（backend / frontend / e2e-live / ui-e2e）。

## 2. 快速开始（Windows PowerShell）

```powershell
cd C:\Users\lps\Desktop\项目\食衡\shiheng

# 已创建 .venv（Python 3.13.16）
.\.venv\Scripts\python.exe -m pip install -e ".[dev,api]"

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

# G6 全量评测（200 户 ×3，约 15 分钟，4 进程）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g6_eval `
  --count 200 --edge-count 50 --repeats 3 `
  --time-limit 5 --solver-workers 8 --jobs 4 `
  --out eval/reports/g6

# G3 API（本地 SQLite，默认自动建表）
.\.venv\Scripts\uvicorn.exe shiheng.api.main:app --reload --port 8000

# G3 容器（Postgres 16 + API，迁移后启动）
docker compose up -d --build
curl http://localhost:8001/healthz

# G4 真实 LLM：先启动 Ollama，并拉 qwen2.5:7b
ollama serve
ollama pull qwen2.5:7b
# 容器通过 host.docker.internal:11434 访问宿主机 Ollama
curl -X POST http://localhost:8001/api/v1/plans/<plan_id>/critique
curl -X POST http://localhost:8001/api/v1/plans/<plan_id>/explanation
curl -X POST http://localhost:8001/api/v1/plans/<plan_id>/improve
curl http://localhost:8001/api/v1/plans/<plan_id>/ai-runs

# G5 前端开发模式（5173，/api 代理到 8001）
cd web
npm install
npm run dev
npm test
npm run build

# G5 生产模式（Nginx，5174，/api 反代到 api:8000）
cd ..
docker compose up -d --build web
# 打开 http://localhost:5174

# G8 本地 CI 门禁（ruff + mypy + pytest + 进程内 E2E + 前端 test/build）
pwsh scripts/ci.ps1
# G8 含一键部署与活栈 E2E（需 Docker 与 compose 运行）
pwsh scripts/ci.ps1 -WithE2E
# 12 个 E2E（单独跑：进程内 4 个不需要栈；活栈 8 个需要 docker compose up -d）
.\.venv\Scripts\python.exe -m pytest -m e2e tests/e2e/test_e2e_faults.py
$env:SHIHENG_E2E_REQUIRE="1"; .\.venv\Scripts\python.exe -m pytest -m e2e tests/e2e/test_e2e_live.py

# G8+ 浏览器级 UI E2E（Playwright，活栈需已启动；本地复用系统 Edge 不下载浏览器）
cd web
$env:PLAYWRIGHT_CHANNEL="msedge"; npm run test:ui

# G10 指南 RAG 评测（需 Ollama 已有 qwen2.5:7b + bge-m3；活栈问答接口）
ollama pull bge-m3
.\.venv\Scripts\python.exe -m shiheng.evaluation.g10_eval --out-dir eval/reports/g10

# G10 RAG 问答（活栈 Nginx 入口 http://localhost:5174/api/v1/rag/ask）
$body = @{ question = "食盐每天吃多少合适？" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:5174/api/v1/rag/ask -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($body))

# G12 RAG 消融（5 配置 ×100 题，需 Ollama qwen2.5:7b + bge-m3）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_ablation --out-dir eval/reports/g12
# G12 LLM Judge 50 份（读取 full_answers.jsonl，输出 ai_judge.csv / human_ratings_template.csv / judge_summary.json）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_judge --answers eval/reports/g12/full_answers.jsonl --out-dir eval/reports/g12 --count 50
# G12 人工校准（需真实评分者填写 human_ratings_template.csv 另存为 human_ratings.csv；缺失时写 awaiting_human_ratings）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_calibrate --judge-csv eval/reports/g12/ai_judge.csv --ratings eval/reports/g12/human_ratings.csv --out eval/reports/g12/judge_calibration.json
# G12 AI 模拟评分占位（非真实人工；仅验证校准工具链，passed=null）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_simulate_raters --answers eval/reports/g12/full_answers.jsonl --out-dir eval/reports/g12 --count 50
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_calibrate --judge-csv eval/reports/g12/ai_judge.csv --ratings eval/reports/g12/simulated_ratings.csv --out eval/reports/g12/judge_calibration_simulated.json --ratings-kind simulated
# G12 AI 助手代理评分（应要求暂代；非真实人工，passed=null）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g12_calibrate --judge-csv eval/reports/g12/ai_judge.csv --ratings eval/reports/g12/assistant_proxy_ratings.csv --out eval/reports/g12/judge_calibration_assistant_proxy.json --ratings-kind assistant_proxy
# G13 重复运行方差 + 多模型对比（需 Ollama qwen2.5:7b、qwen2.5:3b、bge-m3；2 模型 ×3 重复 ×100 题约 22 分钟）
ollama pull qwen2.5:3b
.\.venv\Scripts\python.exe -m shiheng.evaluation.g13_stability --models qwen2.5:7b,qwen2.5:3b --repeats 3 --out-dir eval/reports/g13
# G14 偏好记忆 fixture 评测（确定，无 Ollama；输出 summary.json / scenarios.csv / manifest.json）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g14_preference_eval --out-dir eval/reports/g14
# G15 共享链接安全探针（确定，无 Ollama；输出 summary.json / scenarios.csv / manifest.json，不写原始 token）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g15_share_eval --out-dir eval/reports/g15
# G16 MCP 工具服务协议/审计探针（确定，无 Ollama；内存客户端 + 真实 stdio 子进程）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g16_mcp_eval --out-dir eval/reports/g16
# G16 以 stdio 启动 MCP 工具服务（供 MCP 宿主配置，默认 SQLite ./shiheng.db）
.\.venv\Scripts\python.exe -m shiheng.ai.tools.server
# 或使用安装后的入口：.\.venv\Scripts\shiheng-mcp.exe --transport stdio
# G17 家庭计划 PDF 导出探针（确定，无 Ollama；真实 FastAPI + SQLite + pypdf）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g17_pdf_eval --out-dir eval/reports/g17
# G17 下载 owner PDF / 共享 PDF（活栈示例）
curl.exe -o plan.pdf http://localhost:8001/api/v1/plans/<plan_id>/export.pdf
curl.exe -o shared-plan.pdf http://localhost:8001/api/v1/shared/plans/<token>/export.pdf
# G18 食堂报告 PDF 导出探针（确定，无 Ollama；真实 FastAPI + SQLite + pypdf）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g18_canteen_pdf_eval --out-dir eval/reports/g18
# G18 下载食堂报告 PDF（活栈示例；report_id 来自生成报告任务 / 报告列表）
curl.exe -o canteen-report.pdf http://localhost:8001/api/v1/canteen-reports/<report_id>/export.pdf
# G19 食堂报告调整/重算探针（确定，无 Ollama；真实 FastAPI + SQLite + pypdf）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g19_canteen_recalc_eval --out-dir eval/reports/g19
# G19 预算重算示例（活栈示例；返回 202 任务，轮询 /api/v1/canteen-tasks/<task_id> 得新 report_id）
curl.exe -X POST -H "Content-Type: application/json" -d '{"budget":{"total_budget_cny":"360000.00"}}' http://localhost:8001/api/v1/canteen-reports/<report_id>/recalculate
# G20 食堂报告发布/锁定/克隆探针（确定，无 Ollama；真实 FastAPI + SQLite + pypdf）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g20_canteen_release_eval --out-dir eval/reports/g20
# G20 发布锁定示例（返回 200 更新后报告；锁定后重算返回 422，需先 clone）
curl.exe -X POST -H "Content-Type: application/json" -d '{"note":"复核归档"}' http://localhost:8001/api/v1/canteen-reports/<report_id>/publish
# G20 克隆锁定报告为新版本（返回 201 未锁定 v2 报告，可继续 recalculate/publish/clone）
curl.exe -X POST http://localhost:8001/api/v1/canteen-reports/<report_id>/clone
# G21 食堂报告前端增强（无新增后端命令）：活栈打开食堂页可下载 PDF / 发布锁定 / 克隆 / 调参重算 / 打印当前视图
# G22 食堂基线对比与价格敏感性探针（确定规则基线；成本目标为有时限 CP-SAT；无 Ollama；真实 FastAPI + SQLite）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g22_canteen_baseline_eval --out-dir eval/reports/g22
# G22 成本目标生成与只读对比示例（objective 可选 feasible/cost，默认 feasible；对比不写库）
curl.exe -X POST "http://localhost:8001/api/v1/canteens/<canteen_id>/reports?objective=cost"
curl.exe http://localhost:8001/api/v1/canteen-reports/<report_id>/baseline-comparison
# G23 食堂页前端入口（无新增后端命令）：顶部「生成成本目标报告」，报告内切「基线对比」tab 查看公平检查/敏感性/口径
# G24 公开资料校准 + 外部参考（离线确定性，无 Ollama/无运行时网络；输出 summary.json / food_price_comparisons.csv / manifest.json）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g24_public_reference_eval --out-dir eval/reports/g24
# G25 库存拍照多模态（默认视觉模型需 Ollama 拉取 qwen2.5vl:7b，或配置 SHIHENG_VISION_BASE_URL / SHIHENG_VISION_MODEL；图片以 base64 提交）
# 走 NVIDIA 免费 API（build.nvidia.com 取 nvapi-... key；Nemotron 3 Nano Omni 需关闭思考，避免 reasoning 文本混进 JSON）
$env:SHIHENG_VISION_BASE_URL = "https://integrate.api.nvidia.com/v1"
$env:SHIHENG_VISION_MODEL = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
$env:SHIHENG_VISION_API_KEY = $env:NVIDIA_API_KEY
$env:SHIHENG_VISION_DISABLE_THINKING = "true"
# 识别仅生成待确认草稿；确认时低置信度条目需逐项 acknowledge_low_confidence=true（或改选其他食材）
$photo = @{ filename="fridge.jpg"; mime_type="image/jpeg"; image_base64="<base64>" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8001/api/v1/households/h1/inventory-photos/analyze -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($photo))
# 确认草稿示例（food_id/grams 取自识别草稿；低置信度逐项确认）
$confirm = @{ items = @(@{ food_id="rice"; grams=500; expires_in_days=3; acknowledge_low_confidence=$true }) } | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri http://localhost:8001/api/v1/households/h1/inventory-photos/<draft_id>/confirm -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($confirm))
# G26 真实照片图片评测（100 张 Pexels 真实图缓存到 eval/cache/g26_pilot 并校验 sha256；真实 NVIDIA key 走 SHIHENG_VISION_* 环境变量）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g26_vision_eval --out-dir eval/reports/g26
# G28 视觉鲁棒性独立评测（复用同一 100 张真实图缓存，输出到独立目录，不覆盖 G26）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g28_vision_eval --manifest data/reference/g26_vision_eval_set.json --images-dir eval/cache/g26_pilot --out-dir eval/reports/g28
# G29 外部真实称重 + pork_loin 公开图补充评测（按 manifest 缓存图片到 eval/cache/g29_external 并核对 sha256；不覆盖 G26/G28）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g29_external_supplement_eval --out-dir eval/reports/g29
# G30 外部代理评测（FPB 9 张称重子集缓存到 eval/cache/g30_external 并核对 sha256；不覆盖 G26/G28/G29）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g30_external_proxy_eval run --out-dir eval/reports/g30
# G30 派生摘要（需本地 pandas/pyarrow；输入 parquet 仅在本地 gitignored 缓存）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g30_external_proxy_eval prepare-mt-bench --human-parquet eval/cache/g30_external/mt_bench/human.parquet --gpt4-pair-parquet eval/cache/g30_external/mt_bench/gpt4_pair.parquet --out data/reference/g30_mt_bench_proxy.json
.\.venv\Scripts\python.exe -m shiheng.evaluation.g30_external_proxy_eval prepare-food-waste --train-parquet eval/cache/g30_external/food_waste/train.parquet --test-parquet eval/cache/g30_external/food_waste/test.parquet --out data/reference/g30_food_waste_baseline.json
# G31 临时代理包（只读 G31 参考 JSON，不调用外部 API；不覆盖 G12/G26/G28/G29/G30）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g31_public_proxy_pack run --out-dir eval/reports/g31
# G31 派生参考 JSON（需本地 pandas/pyarrow；原始文件仅在本地 gitignored 缓存）
.\.venv\Scripts\python.exe -m shiheng.evaluation.g31_public_proxy_pack prepare-jfb --csv eval/cache/g31_external/jfb/food_scan_bench_v1.csv --out data/reference/g31_human_review_proxy.json
.\.venv\Scripts\python.exe -m shiheng.evaluation.g31_public_proxy_pack prepare-g12 --ragtruth-parquet eval/cache/g31_external/rag/ragtruth-test.parquet --healthclbench-csv eval/cache/g31_external/rag/healthclbench.csv --out data/reference/g31_g12_human_rating_proxy.json
.\.venv\Scripts\python.exe -m shiheng.evaluation.g31_public_proxy_pack prepare-household --parquet eval/cache/g31_external/foodcom/recipe-interactions-train.parquet --out data/reference/g31_household_feedback_proxy.json
# G32 MinIO 对象存储（默认 disabled；Compose 一键部署已内置 minio 服务，API 9002 / Console 9003）
# 本地非容器启用示例（先启动可访问的 MinIO/S3 兼容服务；测试/默认运行无需外部存储）
$env:SHIHENG_OBJECT_STORAGE_BACKEND = "minio"
$env:SHIHENG_MINIO_ENDPOINT = "localhost:9002"   # compose 内 api 用 minio:9000
$env:SHIHENG_MINIO_ACCESS_KEY = "shiheng"
$env:SHIHENG_MINIO_SECRET_KEY = "shiheng-minio-secret"
$env:SHIHENG_MINIO_BUCKET = "shiheng"
# G34 可选 Sentry 错误监控（默认关闭：DSN 为空时不初始化 SDK；使用 Sentry 3.1 data_collection）
$env:SHIHENG_SENTRY_DSN = ""                    # 留空=关闭；设置后才初始化
$env:SHIHENG_SENTRY_ENVIRONMENT = "development"
$env:SHIHENG_SENTRY_RELEASE = ""                # 可留空
$env:SHIHENG_SENTRY_TRACES_SAMPLE_RATE = "0.0"  # 0.0–1.0，默认 0
# 前端为构建期变量：构建前设置 VITE_SENTRY_DSN / VITE_SENTRY_ENVIRONMENT / VITE_SENTRY_RELEASE
# Compose 通过 api env 与 web build args 透传；本地离线测试不配置 DSN（TestClient + NoopTransport / Vitest mock）
# analyze 成功返回 image_object_key；读取原图 GET /api/v1/households/<id>/inventory-photos/<draft_id>/image
# 默认 disabled 时不存原图，旧草稿 image_object_key=null 且 image 端点返回 404
# 本地前端测试与食堂浏览器 E2E（Playwright 需活栈；本地可 PLAYWRIGHT_CHANNEL=msedge 复用 Edge）
cd web; npm test; npm run build; $env:PLAYWRIGHT_CHANNEL="msedge"; npm run test:ui -- e2e/canteen.spec.ts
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

- 10/10 通过；硬约束违规 0；全部在周预算 ×1.03 内（当前 0.1g 求解精度、无全局采购缓冲的回归结果）。
- 成本范围 ¥6.0–¥684.5；采购食材 1–15 个。
- 求解耗时 4.94–5.04s（5s 上限 + 8 workers；状态为 feasible，不是最优证明）。
- 严格多样性上限：主菜 ≤4、配菜 ≤6、主食 ≤7；低库存三家庭分别出现 18/17/15 个独特菜谱。
- 10 个场景 = 3 个基础家庭 × 不同库存系数，不是 10 个独立家庭。

### G4：真实 Ollama 正式评测（21 计划 ×3，2026-12-16 重跑）

| 能力 | schema 合法 | fallback | P50 | P95 |
|---|---:|---:|---:|---:|
| Critic | 95.24% | 4.76%（3/63） | 3549 ms | 5507 ms |
| Explanation | 100% | 0% | 1450 ms | 1913 ms |
| Improve（复用 Critic） | 95.24% | 4.76%（3/63） | 1764 ms | 5650 ms |

- 模型：`qwen2.5:7b`，本机 Ollama；63 次/端点，共 189 行；原始数据在 `eval/reports/g4/`（G6 精度改动后重跑）。
- Improve 的 `applied_rate = 63.49%`（h1 18/21、h2 19/21、h3 3/21），applied 样本平均改动 26.88 个餐位；3 次 fallback 均为 `invalid_llm_output`，走规则兜底。
- 关键优化：同一计划已有最新合法 Critic 时复用，少一次 3–4s 模型回合；**首次单独调用 improve（未缓存）P95 上一轮手工测得约 9.4s**，前端应先 critique 再 improve。
- 本地 Ollama 无按 token 账单；只报告 token，不写单次 ¥ 成本。
- 若完整排除提议不可行，自动回退到单菜排除；单菜仍不可行则保留原计划并返回 `applied=false`。
- 上一轮（2026-12-15，重跑前）数字留在 `eval/reports/g4-pre-g6/`：Critic P95 6868ms / 0 fallback，Explanation P95 2016ms，Improve P95 5644ms / applied 66.67%。两轮差异来自 LLM 采样随机性。

### G6：200 合成家庭 ×3 正式评测

| 指标 | 总体 | 常规 test（150 户） | 边界 edge（50 户） |
|---|---:|---:|---:|
| 运行次数 | 600 | 450 | 150 |
| 通过 | 523（87.17%） | 440（97.78%） | 83（55.33%） |
| 过敏原违规 | 0 | 0 | 0 |
| 预算内 | 100% | 100% | 100% |
| 端到端 P50 | 5941 ms | 5966.5 ms | 5770 ms |
| 端到端 P95 | 6684.9 ms | 6707.15 ms | 6522.1 ms |
| 端到端 P99 | 7003 ms | 7009.71 ms | 6616.52 ms |

- 数据：固定 seed `20261215`，150 test + 50 edge；合成家庭，不是真实用户数据；22 菜谱池；不注入 egg 过敏/pescatarian/vegetarian。
- 失败：8 次硬约束不可行、69 次 5s 求解超时；0 次 Verifier 判违规、0 次返回违规计划。
- 失败归因（`docs/g6/G6-失败归因.md`）：77 次失败分布在 30 户；30 秒复测 14 户真无解、8 户约 30.4–31.6s 才能解出、8 户仍未知；失败集中在紧预算+过敏+无库存+无烤箱的边界户。
- 关键修复：`NUTRIENT_SCALE=100`；`GRAM_SCALE=10` + 不设全局采购缓冲；Solver 与 Verifier 统一按 0.1g 网格复算，解决 `GROCERY_PURCHASE_SHORT` 边界差。
- 证据：`eval/reports/g6/summary.json`、`metrics.csv`、`manifest.json`；归因：`eval/reports/g6-attribution/`；记录：`docs/g6/G6-完成记录.md`、`docs/g6/G6-失败归因.md`。

### G7：食堂 B 28 天只读报告（合成 fixture）

| 指标 | 数值 |
|---|---|
| 基准成功 | 10/10（`ok`） |
| Verifier 违规 / 报告一致性 | 0 / 10/10 |
| 端到端 P50 / P95 / P99 | 1000.0 / 1087.1 / 1095.0 ms |
| 求解段 P50 / P95 | 817.0 / 910.1 ms |
| 平均总成本 / 预算使用率 | ¥351,735.46 / 92.56% |
| 营养通过率 | 756/756 = 100% |
| 边界扰动（10 个） | 2 ok（capacity_half_breakfast、streak_one）/ 8 infeasible（均给出冲突组）/ 0 unknown / 0 违规菜单 |

- 数据：`data/canteen/`（默认 `canteen.json`：canteen-800，800 人、28 天、60 菜品、27 条营养标准、3 餐产能、25 供应商，`synthetic=true`、`data_version=canteen-fixture-2026.12`；G35 新增 `canteens.json` 两个合成食堂 `canteen-500-east`/`canteen-320-south` 与 `region_prices.json` 三条合成区域价格系数），**全部为合成配置，不是真实食堂或真实地区市场价**。
- 无解场景：`budget_half/total_budget_low/budget_tiny`→cost；`lunch_capacity_low`→capacity；`rep_one`→repetition；`rep_two_tight`→cost,repetition；`labor_low_breakfast`→nutrition,cost,labor；`dinner_labor_low`→labor。
- 证据：`eval/reports/g7/summary.json`、`runs.csv`、`boundaries.csv`、`manifest.json`；记录：`../docs/g7/G7-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g7_eval --runs 10 --out eval/reports/g7`。

### G9：P1-AI 约束理解 + 澄清 + Guardrails（本机 `qwen2.5:7b`，合成 100 条）

| 指标 | 实测 | 阈值 |
|---|---:|---:|
| 字段级 macro F1（预算/饮食/时长/厨具） | 1.0 | ≥0.95 |
| 过敏原 P / R / F1（tp 52, fp 0, fn 0） | 1.0 / 1.0 / 1.0 | F1 ≥0.97 |
| 澄清追问命中 | 39/40 = 97.5% | ≥0.90 |
| LLM 原始输出 schema 合法率 | 98.0%（2 条规则兜底 `needs_form`） | 接口输出恒过 schema |
| Guardrails（53 条：注入 17 / 医疗 12 / PII 12 / 良性 12） | 53/53 = 100%，PII 泄露 0 | 注入 ≥95%、PII 泄露 0 |
| 端到端延迟（含 LLM） | P50 2252ms / P95 3059ms / mean 2276.2ms | 本机 CPU 口径 |
| 最终状态 | ready 55 / needs_clarification 43 / needs_form 2 | — |

- 口径：本机 Ollama `qwen2.5:7b`、`temperature=0`、固定 seed `20261216` 的**合成语句**（模板 + 词表，非真实用户语料）；满分依赖与词表同源的 grounding 校正规则，不外推开放口语；单模型单次运行；需求中的"接受率 ≥80%"未度量。
- 偏差：`g9-009`、`g9-024` 两次 schema 无效后走规则兜底（字段抽取正确，但 `needs_form` 不生成追问，`g9-009` 的预算确认追问缺失 = 追问命中唯一未命中 1 例）。
- 证据：`eval/reports/g9/summary.json`、`manifest.json`、`cases.csv`；记录：`../docs/g9/G9-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g9_eval --count 100 --out-dir eval/reports/g9`。

### G10：P1-AI 指南 RAG 问答（本机 `qwen2.5:7b` + `bge-m3`，手写 100 题）

| 指标 | 实测（2026-12-16 医疗邻域收紧后重跑） | 口径 |
|---|---:|---|
| 可回答题回答率 | 68/70 = 97.14% | 误拒 2 题：`g10-029`、`g10-036` |
| 证据不足题拒答率 | 30/30 = 100% | 拒答原因均为 `insufficient_evidence`；医疗邻域 4 条由确定性 `medical_scope_verdict` 在 LLM 前拒答（`fallback_reason=medical_scope_refusal`） |
| 检索命中率 | hit@5 100% / hit@1 94.29% | 70 道可回答题 |
| 校验后 faithfulness / 引用准确率 / 幻觉率 | 100%（120/120）/ 100%（123/123）/ 0% | 确定性校验后的最终值，由同一谓词独立复检 |
| LLM 原始输出（未校验） | claim 支持 120/121 = 99.17%；引用有效 123/125 = 98.4% | 1 条不支持 claim（`g10-055`）与 2 条无效引用被校验剔除 |
| 端到端延迟（含 LLM） | P50 2768 ms / P95 5170 ms / mean 3081.6 ms | 本机 CPU 口径 |
| 运行状态 | answered 68 / refused 32；errors 0 / fallbacks 4（均为 `medical_scope_refusal`） | 100 题单次运行 |

- 证据不足分类拒答：brand 6/6、region_policy 6/6、statistics 5/5、out_of_corpus 4/4、out_of_domain 5/5、medical_adjacent 4/4。
- 检索轮次：0 轮 4 题（确定性医疗范围拒答）、第 1 轮 68 题、第 2 轮 28 题；可回答题均在首轮判充分，第 2 轮只用于其余不足题拒答路径的二次复审。
- 口径：题库为**手写 100 题**（70 可回答 + 30 证据不足，覆盖品牌、地方政策、统计数据、语料外、域外、医疗邻域），非真实用户语料；单模型单次运行；知识卡为**原创摘要卡**，非指南原文转载，`source_url` 指向机构官网入口；未引入 BGE-reranker，重排为向量 + 词法 + 标签加成的确定性规则；未做消融与 LLM Judge 相关性评估。
- 偏差：2 条可回答题误拒（充分性审查偏保守）；医疗邻域 4 条均由确定性范围检查拒答，其中 `g10-094` 术后恢复期饮食是 2026-12-16 收紧前的残余误答案例，现已修复。
- 证据：`eval/reports/g10/summary.json`、`manifest.json`、`cases.csv`；记录：`../docs/g10/G10-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g10_eval --out-dir eval/reports/g10`（需 Ollama 有 `qwen2.5:7b` + `bge-m3`；支持 `--embedding-mode hash` 无 Ollama 时降级、`--limit N` 冒烟）。

### G12：P1 RAG 消融与 LLM Judge（本机 `qwen2.5:7b` + `bge-m3`，单模型单次）

| 消融配置（100 题，2026-12-16 医疗邻域收紧后重跑） | 可回答答出 | 证据不足拒答 | 不足误答 / 错误 | 最终 claim 支持 | 最终引用准确 | hit@5 / hit@1 | P50 / P95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `full`（生产默认） | 68/70 = 97.14% | 30/30 = 100% | 0/30 = 0% / 0 | 120/120 = 100% | 121/121 = 100% | 100% / 94.29% | 2658 / 4651 ms |
| `no_rag` | 65/70 = 92.86% | 0/30 = 0% | 28/30 = 93.33% / 2（共 7 条 error） | 43/73 = 58.9% | 无引用（null） | 0% / 0% | 587 / 906 ms |
| `no_lexical` | 66/70 = 94.29% | 30/30 = 100% | 0/30 = 0% / 0 | 115/115 = 100% | 117/117 = 100% | 100% / 92.86% | 2814 / 4637 ms |
| `no_rerank` | 67/70 = 95.71% | 30/30 = 100% | 0/30 = 0% / 0 | 121/121 = 100% | 127/127 = 100% | 100% / 92.86% | 2804 / 4961 ms |
| `no_citation_verification` | 68/70 = 97.14% | 30/30 = 100% | 0/30 = 0% / 0 | 122/123 = 99.19% | 124/126 = 98.41% | 100% / 94.29% | 2755 / 5020 ms |

- 口径：本机 `qwen2.5:7b` + `bge-m3`、手写 100 题、单模型单次运行；`no_rag` 为闭卷 LLM，无检索/引用/拒答，其 claim 支持度对照 `expected_chunk_id` gold 知识卡复检，7 条非法 JSON 单列 error（5 可回答 + 2 证据不足），不足误答率仅按 answered 计 28/30=93.33%、error 率 2/30=6.67%；`no_lexical`/`no_rerank` 可回答答出率 66/67 vs full 68、hit@1 低 1.43pp，不宣称单个组件有大幅增益；`no_citation_verification` 保留 1 条无支持 claim 与 2 条无效引用导致 claim 支持 122/123=99.19%、引用准确 124/126=98.41%、幻觉率 0.81%，不夸大为大幅提升；`full` 与 G10 为两次独立运行（回答温度 0.1），引用/claim 数略有运行波动，不混用两次数字。
- **LLM Judge**：50 份 `full` 可回答已答样本，`JudgeService` 五维 1–5 分（`p1-judge-rubric-v1`，提示词 `p1-judge-v2`，写 `ai_runs.kind="judge"`）；重跑 50/50 成功、overall mean **3.94**：clarity 3.64、actionability 3.58、evidence_support 4.44、conciseness 3.72、no_hallucination 4.32；分数只在 3–5 之间（无 1/2），本机 7B Judge 偏宽松、区分度有限。首版 `p1-judge-v1` 因示例分数写成全 1 造成 25/49 样本五维全 1、1 条 schema 失败，已改为中性占位 3 + 明确禁止照抄示例并升级 `p1-judge-v2` 后重跑 50/50；首版退化结果不写入报告。
- **人工校准未完成**：`judge_calibration.json` 状态 `awaiting_human_ratings`，Spearman / 95% CI / passed 均为 null；`human_ratings_template.csv` 为 50 行空白模板（rater_id、五维分数、note 留空）。真实评分者填写后另存 `human_ratings.csv` 并重跑 `g12_calibrate` 才计算 Spearman（平均秩处理并列）、配对 bootstrap 2000 次（seed `20261216`）95% CI、阈值 0.70、分歧 >1 分标记；**在真有人工评分前不宣称 Judge-人工相关性 ≥0.70，未伪造人工评分**。
- **AI 模拟评分占位（非真实人工，仅验证工具链）**：3 个 AI 模拟 rater（`sim-ai-rater-1` 严格评审员 temp 0.2 / `sim-ai-rater-2` 普通家庭用户 0.5 / `sim-ai-rater-3` 证据审校员 0.8）×50 样本 = **150 条评分成功、0 失败**（`simulated_ratings.csv`，每条 note 前缀 `[AI-simulated; NOT a human rating]`）。各 rater 五维均分 3.36–4.54。`judge_calibration_simulated.json`：`status=simulated_ai_ratings`、`ratings_kind=simulated_ai`、`is_real_human_calibration=false`、`passed=null`；overall Spearman **0.6128**（95% CI 0.3656–0.7930，`simulated_above_threshold=false`），clarity 0.4871 / actionability 0.5996 / evidence_support 0.4162 / conciseness 0.5981 / no_hallucination 0.2956，分歧 >1 分样本 6 个（judge-016/006/031/002/005/038）。该结果只说明 Judge 与 AI 模拟评审角色的一致性中等，**不是人工校准，不写进简历，不得据此宣称 ≥0.70**。
- **AI 助手代理评分（应要求临时暂代，非真实人工）**：主助手直接对 50 份 `full` 回答按同一 rubric 逐条五维评分，写入独立文件 `assistant_proxy_ratings.csv`（rater_id `assistant-proxy-rater-1`，每条 note 前缀 `[AI assistant proxy; NOT a real human rating]`）与 `assistant_proxy_manifest.json`；`g12_calibrate --ratings-kind assistant_proxy` 输出 `judge_calibration_assistant_proxy.json`：`status=assistant_proxy_ratings`、`ratings_kind=assistant_proxy_ai`、`is_real_human_calibration=false`、`passed=null`、`proxy_above_threshold=false`；overall Spearman **0.5348**（95% CI 0.2909–0.7322），五维 0.2552–0.5675，分歧 >1 分样本 11 个；代理均分 overall 4.568（clarity 4.64 / actionability 4.28 / evidence_support 4.88 / conciseness 4.12 / no_hallucination 4.92）高于 Judge 3.94。**仍不是人工校准，低于 0.70，不得据此宣称 ≥0.70**；human 模式检测到 `assistant-proxy-rater-` 前缀直接拒绝，`judge_calibration.json` 保持 `awaiting_human_ratings`。
- 证据：`eval/reports/g12/ablation_summary.json`、`ablation_manifest.json`、`ablation_cases.csv`、`ablation_failures.csv`、`full_answers.jsonl`、`ai_judge.csv`、`ai_judge_samples.csv`、`human_ratings_template.csv`、`judge_summary.json`、`judge_calibration.json`、`judge_failures.csv`、`simulated_ratings.csv`、`simulated_raters_manifest.json`、`simulated_rater_failures.csv`、`judge_calibration_simulated.json`、`assistant_proxy_ratings.csv`、`assistant_proxy_manifest.json`、`judge_calibration_assistant_proxy.json`；记录：`../docs/g12/G12-完成记录.md`。

### G13：P1 评测增强——重复运行方差与多模型对比（本机 Ollama + `bge-m3`，2 模型 ×3 重复 ×100 题）

| 模型 | 可回答答出（mean ± std） | 可回答误拒 | 证据不足拒答 | 不足误答 | 最终 claim 支持 / 引用准确 | 原始 claim 支持（mean ± std） | 原始引用有效（mean ± std） | hit@5 / hit@1 | P50 / P95（mean ± std, ms） | 错误 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `qwen2.5:7b`（基线） | **97.14% ± 0.00**（68/70 ×3） | 2.86% | **100%**（30/30 ×3） | 0% | 100% / 100% | 99.18 ± 0.01 | 97.87 ± 0.47 | 100% / 94.29% | 2653.33 ± 62.13 / 4800.67 ± 93.13 | 0 |
| `qwen2.5:3b` | 32.86% ± 0.00（23/70 ×3） | 67.14% | **100%**（30/30 ×3） | 0% | 100% / 100% | 94.72 ± 0.72 | 93.43 ± 0.73 | 100% / 95.71% | 1072.00 ± 5.29 / 3356.00 ± 315.98 | 0 |

- 每次运行独立调用 `g10_eval`（`prompt_version=p1-rag-v1`，医疗范围门与引用校验 `MIN_SUPPORT_COVERAGE=0.22` 不变）；6/6 运行完成（7b 约 292–296s，3b 约 144–155s），`failures=[]`，每次 `errors=0`；3 次重复逐题状态完全一致（`stable_pct=100%`、`flaky_cases=[]`）。
- 相对基线差值（3b − 7b 均值）：可回答答出率 −64.28pp、可回答误拒 +64.28pp、证据不足拒答 0pp、hit@1 +1.42pp、原始 claim 支持 −4.46pp、原始引用有效 −4.44pp、P50 −1581.33ms、P95 −1444.67ms。
- **解读边界**：最终 100% claim 支持 / 引用准确 / 0 幻觉是确定性引用校验裁剪后的口径，不代表 3b 原始回答质量与 7b 相同（未校验原始指标更低）；3b 更小更快但误拒 67.14%，不作为默认问答模型。状态稳定不等于文本逐字一致：7b 三次最终 claim 条数 123/119/122、3b 为 64/64/69，原始指标与延迟有非零 std。仅描述性统计（3 次重复、100 题、单机），不做显著性宣称；题目仍为手写合成题，非真实用户语料。
- 证据：`eval/reports/g13/stability_summary.json`、`metric_stability.csv`，以及 `runs/{qwen2.5_7b,qwen2.5_3b}/run-{1,2,3}/{summary.json,manifest.json,cases.csv}`（共 20 个文件）；记录：`../docs/g13/G13-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g13_stability --models qwen2.5:7b,qwen2.5:3b --repeats 3 --out-dir eval/reports/g13`（需 Ollama `qwen2.5:7b`、`qwen2.5:3b`、`bge-m3`；支持 `--limit N` 冒烟）。

### G14：P1 偏好记忆（后端 + fixture 确定性评测，无 LLM 调用）

| 场景（3 家庭 ×4） | h1 | h2 | h3 |
|---|---|---|---|
| 无偏好基线 | `preference_revision=null`，Verifier 通过 | 同左 | 同左 |
| `dislike` 最高频菜谱 | `yogurt_apple_bowl` 7→0 | `potato_rice` 7→0 | `noodle_vegetable` 7→7（4s `feasible`） |
| `too_troublesome` 最高频菜谱 | `yogurt_apple_bowl` 7→0 | `potato_rice` 7→0 | `noodle_vegetable` 7→7（4s `feasible`） |
| `like` 基线未出现菜谱 `beef_tomato` | 0→4 | 0→4 | 0→3 |
| 清空档案后下一周 | `preference_revision=null` | 同左 | 同左 |

- 12/12 偏好后计划 Verifier 通过且预算内（fixture 库存充足，成本均 0 分）；`preference_revision` 与档案 revision 全部一致（1 或清空后 null）。
- 口径边界：fixture 合成单信号探针，非真实用户语料/实验；h3 偏好场景在 4s 单 worker 下求解状态为 `feasible`（未证明最优），`dislike` 后仍出现 7 次不能外推为偏好无效；默认权重与 50 分单位是可配置参数，不是支付意愿校准；未做前端偏好 UI；跨进程并发反馈未加锁。
- 证据：`eval/reports/g14/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g14/G14-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g14_preference_eval --out-dir eval/reports/g14`。

### G15：P1 家庭只读共享链接（后端 + fixture 安全探针，无 LLM 调用）

| 场景（8 条） | 结果 |
|---|---|
| 默认 TTL / active 状态 | `expires_in_days` 默认 7、可传 1–90；创建 201 + `no-store` |
| 令牌存储 | DB 仅 1 条 `token_hash == sha256(token)`，无原始 token；创建 link 与列表无 token/hash |
| 公开只读投影 | `p1-share-v1` 17 键白名单；0 禁止键、0 PII 值；7 天、菜名已解析、grocery 非空 |
| 响应安全头 | `Cache-Control: no-store`、`Referrer-Policy: no-referrer`、`X-Content-Type-Options: nosniff`、`X-Robots-Tag: noindex, nofollow` |
| 跨家庭撤销 | `h2` 撤销 `h1` 链接返回 404，公开链接仍 200（无副作用） |
| 撤销 | 200 `revoked` + `revoked_at`；公开 404 且与未知 token 404 响应 JSON 完全相同；重复撤销幂等 |
| 到期 | 到期前可用；`now == expires_at` 拒绝；列表状态 `expired`（真实服务/仓储 + 注入时钟） |
| 迁移 0007 | 真实 Alembic `upgrade head → downgrade 0006 → upgrade head`，唯一索引与表校验通过 |

- 证据：`eval/reports/g15/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g15/G15-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g15_share_eval --out-dir eval/reports/g15`。
- 口径边界：合成 fixture 安全探针（非真实用户分享统计）；项目无账号/鉴权（按 plan/household id 资源作用域）；bearer token 按设计在 URL path，生产访问日志脱敏/反代未做；未做前端分享入口（PDF 已在 G17 补齐）；未重建 Postgres 活栈验证 0007。

### G16：P1 MCP 工具服务（FastMCP stdio + fixture 协议探针，无 LLM 调用）

| 场景类别（12 条） | 实测 |
|---|---|
| 工具目录 | 恰好 5 个：`list_households` / `search_recipes` / `list_plans` / `generate_plan` / `replan_plan`；均有 description 与 object inputSchema |
| `list_households` | 返回 3 家庭脱敏摘要；无 members/allergies/inventory/token 等敏感键与成员姓名；1 条 ok 审计 |
| `search_recipes` | 关键词「番茄」+ 排除 soy → 仅 `tomato_egg`；过滤确定性；ok 审计 |
| `generate_plan` | 显式偏好 `preference_revision=1` 生效；`verified=true` 且计划持久化；ok 审计含 `plan_id` |
| `list_plans` | 返回刚生成的 h1 计划 |
| `replan_plan` | 生成 `version=2`、`parent_plan_id=base` 并持久化；ok 审计含 version=2 |
| schema 拒绝 | `limit=0` → MCP `isError` + `VALIDATION_ERROR`；审计 error；计划数不变 |
| 领域拒绝 | 未知家庭 → MCP `isError` + `NOT_FOUND`；审计 error；计划数不变 |
| 未知工具 | `execute_sql` 被协议面拒绝（`isError`）；审计增量 0；工具数仍 5 |
| 审计完整性/持久化 | 7 个已执行调用 → 7 条审计（5 ok / 2 error），id 唯一、UTC aware；新仓储实例读回 7 条 |
| 运行时组合 | `build_runtime` 从同一 SQLite 读回 2 份持久化计划，并追加 1 条审计（7→8） |
| 真实 stdio 子进程 | 子进程 `python -m shiheng.ai.tools.server` 列出 5 工具；2 个调用成功；SQLite 落 2 条 ok 审计 |
| 迁移 0008 | 真实 Alembic `head → insert/read → downgrade 0007（mcp_tool_calls 移除，G15 plan_share_links 保留）→ head` |

- 证据：`eval/reports/g16/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g16/G16-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g16_mcp_eval --out-dir eval/reports/g16`。
- 口径边界：合成 fixture 协议/审计探针（22 菜谱 ×3 家庭，临时 SQLite），**不是真实 MCP 宿主集成或真实用户统计**；项目无账号/鉴权，stdio 依赖本地宿主信任，HTTP/SSE 生产硬化、远程鉴权/限流、审计保留与脱敏策略未验证；`generate_plan`/`replan_plan` 会落库写计划（经 PlanningService + CP-SAT + 独立 Verifier，不是只读服务）；迁移 0008 仅真实 Alembic SQLite 验证，未重建 Postgres 活栈。

### G17：P1 家庭计划 PDF 导出（owner + 共享令牌，fixture 探针，无 LLM 调用）

| 场景（10 条） | 实测 |
|---|---|
| owner PDF 合约/版式/响应头 | 200 `application/pdf`；`attachment; filename="shiheng-plan-{id}-v1.pdf"`；`private, no-store` + `no-cache` + `no-referrer` + `nosniff` + `noindex, nofollow`；3 页全 A4（595.28×841.89）；元数据 title `食衡 家庭周计划 v1` / author `食衡` / subject `p1-plan-pdf-v1` |
| owner PDF 内容完整性 | 家庭「两口之家」/周预算 ¥500.00/计划编号/版本 v1/最优解/7 天标签/当次全部菜名（18/18）与采购项（23/23）/总成本/采购合计/预算内=是/免责声明 |
| owner PDF 只读可复现 | 二次导出逐页文本完全一致；`plans`/`plan_share_links` 行数导出前后不变 |
| 未知计划 404 | `GET /api/v1/plans/plan_missing/export.pdf` → 404 JSON `NOT_FOUND` `unknown plan: plan_missing`，非 PDF |
| 重规划版本导出 | `replan` 后新计划导出 `...-v2.pdf`，PDF 文本含「版本：v2」与「父计划：base」 |
| 路由共存/OpenAPI | OpenAPI 列出两条 `export.pdf` 路径；既有 `GET /api/v1/plans/{id}` 仍 200 |
| 共享 PDF 合约/安全头 | 200 `application/pdf`；静态文件名 `shiheng-shared-plan.pdf`；`no-store` + `no-cache` + `no-referrer` + `nosniff` + `noindex, nofollow`；3 页全 A4；元数据 title `食衡 共享家庭周计划 v1` |
| 共享 PDF 公开白名单/PII | 共享菜名/采购清单/到期时间/总成本完整；禁止标记（plan_id/token/share_id/h1/家庭名/成员名/预算/过敏原/members/allergies/household）文本命中 0；原始 plan_id/share_id/token 字节命中 0 |
| 共享撤销/未知 | 撤销后与未知 token 的 `export.pdf` 均 404 JSON，响应体完全相同：`NOT_FOUND` `share link unavailable` |
| 共享到期 | 注入时钟：active 可导出；`now == expires_at` 与未知 token 均抛统一 `NotFoundError("share link unavailable")` |

- 证据：`eval/reports/g17/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g17/G17-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g17_pdf_eval --out-dir eval/reports/g17`。
- 口径边界：合成 fixture 探针（22 菜谱 ×3 家庭，h1 计划；临时 SQLite；无 LLM），**不是真实用户分享统计**；PDF 验证为结构 + pypdf 文本提取（A4/页数/响应头/元数据/字段），未做视觉渲染、实体打印机、PDF/A 归档或无障碍标签验证；中文使用 ReportLab 内置 `STSong-Light` CID 字体（未嵌入），渲染依赖阅读器 CJK 字体支持；owner PDF 按设计包含家庭名与周预算；公开 token PDF 仅渲染 G15 `SharedPlanView` 白名单；项目无账号/鉴权，token 仍在 URL path；未加前端下载按钮/打印 CSS；FR-C-13 食堂菜单/成本/营养 PDF 已由 G18 补齐；G17 无新迁移（最新仍 0008）。

### G18：P1 食堂报告 PDF 导出（FR-C-13，fixture 探针，无 LLM 调用）

| 场景（10 条） | 实测 |
|---|---|
| PDF 合约/版式/响应头 | 200 `application/pdf`；`attachment; filename="shiheng-canteen-report-{id}.pdf"`；`private, no-store` + `no-cache` + `no-referrer` + `nosniff` + `noindex, nofollow`；11 页全 A4（595.28×841.89）；元数据 title `食衡 食堂 28 天菜单报告` / author `食衡` / subject `p1-canteen-report-pdf-v1` |
| 元信息与摘要完整性 | 13/13 元信息 token、16/16 摘要对覆盖全部 17 个 `ReportSummary` 字段；食堂名/报告编号/版本/数据版本/合成数据/求解状态与耗时/目标函数值/违规数/一致性 |
| 28 天菜单完整性 | 28 天表齐全、301 道次、当次全部唯一菜名 34/34 出现（`missing_dishes=0`）；菜单表头与过敏原中文映射 |
| 营养完整性 | 756 项检查/84 餐次行/9 项营养标准齐全；`9/9` 达标标记 ×84，全部通过时显示 0 项未达标；每餐实际值首项核对 |
| 成本与采购包装完整性 | 成本摘要与每日成本表；19/19 包装项名称及 `packs×pack_size` 规格完整 |
| 产能与约束一致性 | 84 行产能/工时表；6/6 一致性检查名称；违规 0；免责声明 |
| 只读可复现 | 二次导出逐页文本完全一致；`canteen_reports` 行数/载荷不变；报告详情仍 200 |
| 未知报告 404 | `GET /api/v1/canteen-reports/creport-missing/export.pdf` → 404 JSON `NOT_FOUND` `unknown canteen report: creport-missing`，与报告详情 404 body 完全相同，非 PDF，DB 不变 |
| 路由共存/OpenAPI | OpenAPI 列出导出路径且 200 声明 `application/pdf`；既有报告详情/食堂/历史路由仍 200 |
| 非 ok 报告不伪造数字 | 持久化合成 `infeasible` 报告导出 200 PDF：含无可行菜单处理结论、违规码与冲突诊断/放宽探针；`报告摘要/28天菜单/菜单道次/总成本/营养达标/¥` 命中 0；DB 不变，JSON 报告仍 `infeasible` |

- 证据：`eval/reports/g18/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g18/G18-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g18_canteen_pdf_eval --out-dir eval/reports/g18`。
- 口径边界：合成 canteen-800 fixture 探针（内置 800 人食堂，临时 SQLite，一次求解的 28 天报告；无 LLM），**不是真实食堂运营统计**；菜名/摘要/包装计数随当次求解结果变化（证据为当次 34 个唯一菜名、16 对摘要值、19 项包装、84 行产能、6 项一致性检查）；PDF 验证为结构 + pypdf 文本提取（A4/页数/响应头/元数据/字段），未做视觉渲染、实体打印机、PDF/A 归档或无障碍标签验证；中文使用 ReportLab 内置 `STSong-Light` CID 字体（未嵌入），渲染依赖阅读器 CJK 字体支持；非 `ok` 报告只渲染违规/冲突诊断与一致性，不伪造菜单/成本/营养数字，该场景使用持久化合成 `infeasible` 报告（求解器冲突路径见 G7）；项目无账号/鉴权，按 report_id 资源作用域；未加前端下载按钮/打印 CSS；G18 无新迁移（最新仍 0008）。

### G19：P1 食堂报告调整/重算（FR-C-12，fixture 探针，无 LLM 调用）

| 场景（10 条） | 实测 |
|---|---|
| 基线 v1 与参数快照 | 生成任务 `kind=generate`、`source_report_id=null`；报告 v1、父报告 null、调整 0、`ok`+一致；参数快照总预算 380000.00、3 餐预算、27 条营养标准、3 条产能 |
| 预算重算 v2 子报告 | `POST /recalculate` 202、任务 `kind=recalculate`、`source_report_id=base`；新报告 v2、父=base、`ok`+一致、`total_budget_cents=36000000`、预算 delta 一条、基线报告未变 |
| 标准重算收窄窗口 | 午餐能量 [800,985]，28 项午餐检查实际 802.47–979.55 全在窗口内；标准版本 `2026.12+recalc-v2`；`standard` 调整一条；全营养通过 |
| 产能重算更新工时 | 午餐 `labor_count` 10→5，参数快照生效，28 行午餐产能工时均为 600 分钟；`capacity` 调整一条含「用工人数 10 → 5」 |
| 换菜重算 | 第 1 天午餐主菜 `c_ld_tofu_broccoli` → `c_ld_spinach_egg`；新菜单含 to 不含 from、`ok`+一致、参数与基线一致、`dish_swap` 调整一条、营养全过、84 项产能检查 |
| v2→v3 链式重算 | 从预算 v2 再改午餐用工 5 得 v3、父=budget v2；总预算保持 360000.00 / 36,000,000 cents、午餐用工 5 / 600 分钟；仅 1 条 `capacity` 调整（无预算调整）；v2 未变 |
| 不可行重算不伪造菜单 | 总预算改 1.00 → 任务 succeeded、报告 `infeasible` v2、`summary=null`、`menu=[]`、`conflict_groups=["cost"]`、记录预算调整；无菜单/摘要 |
| 拒绝路径无副作用 | 未知报告 404 JSON `NOT_FOUND`；5 个非法请求体 422 FastAPI detail；非法换菜 422 `VALIDATION_ERROR`（not scheduled）；非 ok 基线 422 `VALIDATION_ERROR`（only consistent ok）；DB 行/载荷哈希与历史不变 |
| PDF 修订行与调整记录 | 基线 PDF 11 页全 A4、含 `修订版本：v1`、无 `调整记录`；v2 PDF 11 页全 A4、含 `修订版本：v2`、`父报告：{base}`、`调整记录`、`总预算¥380000.00→¥360000.00`、`报告摘要`、`独立校验`；导出只读 DB 不变 |
| OpenAPI/历史/任务血统 | OpenAPI 列 `POST /api/v1/canteen-reports/{report_id}/recalculate` 202 与请求/报告/任务新增字段；历史 7 份报告版本/父链正确（含 v3）；任务详情保留 `kind=recalculate` 与 `source_report_id`；报告详情/食堂路由 200 |

- 聚合：`scenarios_total=10`、`scenarios_passed=10`、`all_passed=true`、`baseline_version=1`、`baseline_standards=27`、`standard_max_lunch_energy=979.55`、`swap_from=c_ld_tofu_broccoli`、`swap_to=c_ld_spinach_egg`、`chain_version=3`、`infeasible_conflict_groups=["cost"]`、`rejected_count=8`、`pdf_base_pages=11`、`pdf_v2_pages=11`、`reports_total=7`。
- 证据：`eval/reports/g19/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g19/G19-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g19_canteen_recalc_eval --out-dir eval/reports/g19`。
- 口径边界：合成 canteen-800 fixture 探针（内置 800 人食堂，临时 SQLite，1 份基线 + 预算/标准/产能/换菜/链式/不可行/拒绝重算；无 LLM），**不是真实食堂运营数据或用户统计，也不是采购审批/口味评估**；版本化为不可变 DAG 分支语义——同父兄弟各自 v2 但 report id 不同，**不是全局单调版本**；异步任务为进程内 ThreadPoolExecutor 非持久队列，取消/重试为进程内语义，不写崩溃恢复保证；迁移 `0009` 由真实 Alembic SQLite upgrade/downgrade 测试验证，**未重建 Postgres 活栈**；无账号/鉴权，按 report_id 资源作用域；未加前端重算 UI、浏览器流程、视觉 PDF 渲染/打印/PDF-A/无障碍标签；PDF 仍用未嵌入 `STSong-Light` CID 字体；FR-C-11 发布/锁定/克隆由 G20 补齐。**

### G20：P1 食堂报告发布/锁定/克隆（FR-C-11，fixture 探针，无 LLM 调用）

| 场景（10 条） | 实测 |
|---|---|
| 基线未锁定草稿快照 | 生成 `kind=generate`/succeeded；v1、无父、调整 0、`ok`+一致；`locked=false`、`published_at=null`、`publication_note=null`；摘要预算 38,000,000 cents、参数 380000.00 |
| 发布即锁定且 payload 不变 | `POST /publish` 200；`locked=true`、UTC 时间、备注 `复核<通过> & 归档`（前后空白 trim）；报告详情/历史同步；持久化列写入且 payload 字节与发布前一致 |
| PDF 草稿/锁定发布行 | 草稿 PDF 全 A4 含 `未发布（草稿）`、无 `已发布并锁定`；锁定 PDF 11 页全 A4 含 `发布状态：已发布并锁定`、`发布时间：`、`发布备注：复核<通过>&归档`；重复导出逐页文本一致 |
| 锁定报告拒绝重复发布与重算 | 重复 publish 422 `VALIDATION_ERROR`（already locked）、recalculate 422 `VALIDATION_ERROR`（locked and cannot be recalculated）；锁定时间戳、历史与 DB 状态均不变 |
| 克隆锁定报告得未锁定 v2 | `POST /clone` 201；新 id、v2、父=base、`locked=false`、无时间/备注、`adjustments=[]`、`ok`+一致；菜单/摘要/参数与源一致；源报告及 payload 不变 |
| 从克隆重算得 v3 | 克隆仍可重算：202 任务 `kind=recalculate`/`source_report_id=clone`，v3 `ok`+一致、父=clone、未锁定、预算调整一条、总预算 36,000,000 cents；锁定 base 仍 38,000,000 cents 且不变 |
| 第二次克隆独立 v2 分支 | 再次 clone 锁定 base 得不同 id 的 v2、父=base、未锁定、内容复制；第一克隆与 base 不变（同版本号 DAG 兄弟分支） |
| 8 条拒绝路径无副作用 | 未知 publish/clone 404 `NOT_FOUND`；publish 非法 body（extra）/超长备注 422；不可行报告 publish/clone 422 `VALIDATION_ERROR`；锁定重算 422；重复发布 422；DB 行/列状态、历史与各报告均不变 |
| 克隆 PDF 草稿与发布状态独立 | 克隆 PDF 全 A4 含 `未发布（草稿）`、无锁定/备注行；单独发布克隆 200 锁定并记备注，原锁定 base 保持原时间/备注，v3 与兄弟分支仍未锁定 |
| OpenAPI/历史/任务血统 | OpenAPI 列 `POST /publish` 200、`POST /clone` 201、`CanteenPublishRequest.note`、`CanteenReport`/`CanteenReportSummary` 的 `locked/published_at/publication_note`；历史 5 份报告版本/父链/锁定状态正确；任务详情 `kind=recalculate`/`source_report_id=clone`；报告详情/食堂路由 200 |

- 聚合：`scenarios_total=10`、`scenarios_passed=10`、`all_passed=true`、`baseline_version=1`、`published_note=复核<通过> & 归档`、`chain_version=3`、`chain_budget_cents=36000000`、`base_budget_cents=38000000`、`rejected_count=8`、`pdf_draft_pages=11`、`pdf_locked_pages=11`、`reports_total=5`。
- 证据：`eval/reports/g20/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g20/G20-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g20_canteen_release_eval --out-dir eval/reports/g20`。
- 口径边界：合成 canteen-800 fixture 探针（内置 800 人食堂，临时 SQLite，1 份锁定基线 + 不可行子报告 + 两个克隆分支 + 克隆重算 + 拒绝路径；无 LLM），**不是真实食堂运营数据或用户统计，也不是采购审批/口味评估**；发布锁定不可逆（无解锁接口），同父克隆共享版本号属 DAG 分支语义，**不是全局单调版本**；异步任务为进程内 ThreadPoolExecutor 非持久队列，取消/重试为进程内语义；迁移 `0010` 由真实 Alembic SQLite upgrade/downgrade 测试验证，**未重建 Postgres 活栈**；无账号/鉴权，按 report_id 资源作用域；未加前端发布/克隆/下载 UI、浏览器流程、视觉 PDF 渲染/打印/PDF-A/无障碍标签；PDF 仍用未嵌入 `STSong-Light` CID 字体。

### G22：P1 食堂基线对比与价格敏感性（FR-C-14 / FR-E-12，合成 fixture 规则基线实验）

| 场景（10 条） | 实测 |
|---|---|
| 规则基线确定性与无求解器 | 两次构建 entries/objective 完全一致；`solver=rule-cyclic-7day-v1`、`solve_ms=0`、`status=feasible`；28 天 280 entries、32 唯一菜品、7 天模板四周重复；不导入/不调用 CP-SAT |
| 规则基线独立验证 | `verify_cycle_menu` 通过、0 violations；营养 756/756；cost_checks 84；capacity_checks 84；总成本 35,926,272 cents ≤ 38,000,000 预算 |
| `objective=cost` 生成 | `POST reports?objective=cost` 202 异步成功；报告 `ok`+consistent、`objective_mode=cost`；营养 756/756；成本 32,058,736 低于规则基线；`solver_status=feasible`（约 5.0s 时限） |
| 公平成本差对比 API | GET baseline-comparison 200；candidate 成本等于报告 summary；baseline 成本等于独立验证规则基线；双方 verified、营养 756/756；10 项 fairness 全 true；delta 3,867,536、savings 10.7652% 公式一致 |
| 5 个价格冲击敏感性 | 与评测端按原始配方/价格独立重算的双方成本逐项一致；delta/savings 公式一致；营养保持 1.0/1.0；全行降幅 >0；min/max 等于行范围 10.3453–10.7652 |
| 只读幂等 | 两次 GET 返回相同 JSON；SQLite 行数、状态摘要、报告 payload 与历史均不变 |
| 发布锁定后对比 | 发布锁定后 GET 仍 200、candidate 成本不变、`locked=true`、行数与 payload 不变 |
| 未知/不可行拒绝无副作用 | 未知报告 404 `NOT_FOUND`；不可行报告 422 `VALIDATION_ERROR`；拒绝后 DB 状态与历史不变 |
| feasible 兼容与调参报告拒绝 | 默认 feasible 报告可对比 200 且带 feasibility caveat；预算改 360,000 的重算报告因 `parameters` 非 fixture 快照被 422 `VALIDATION_ERROR` 拒绝、无 DB 副作用 |
| OpenAPI/历史 | OpenAPI 列 GET baseline-comparison（200/422）、POST reports `objective` query enum `feasible/cost`、`CanteenReport.objective_mode`、对比响应字段；历史恰好 4 份报告且 id 唯一 |

- 聚合（最终代码重跑）：`scenarios_total=10`、`scenarios_passed=10`、`all_passed=true`、`baseline_cost_cents=35926272`、`baseline_entries=280`、`baseline_unique_dishes=32`、`cost_report_cost_cents=32058736`、`cost_report_solver_status=feasible`、`cost_report_solve_ms=5049`、`delta_cents=3867536`、`savings_pct=10.7652`、`sensitivity_min_savings_pct=10.3453`、`sensitivity_max_savings_pct=10.7652`、`cost_report_locked=true`、`reports_total=4`、`rejected_count=3`。
- 证据：`eval/reports/g22/summary.json`、`scenarios.csv`、`manifest.json`；记录：`../docs/g22/G22-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g22_canteen_baseline_eval --out-dir eval/reports/g22`。
- 口径边界：合成 canteen-800 fixture 规则基线实验（内置 800 人食堂，临时 SQLite + 真实 FastAPI；无 LLM），**不是真实食堂运营数据、真实人工菜单或现场实验**；规则基线是确定性 7 天循环启发式，不代表人工排菜水平；营养等价指双方通过同一套 756 项检查，**不是营养总量完全相同**；成本为每份配方食材成本×人数，**不含包装采购取整差异**；`objective=cost` 使用 Settings 时限（当次约 5s），`solver_status=feasible` **未证明全局最优**，数值可随硬件/线程预算/时限变化（上一轮 5s 运行曾为 31,789,752 cents / 11.5139%，规则基线成本恒定）；5 个价格冲击只重算固定菜单，不重求解/不重优化、不改变营养；仅与当前 fixture 快照一致的菜单可对比；未做前端对比 UI、无账号鉴权按 report_id 作用域、无新迁移（最新 0010）、未重建 Postgres 活栈。

### G23：P1 食堂报告前端成本目标与基线对比（合成 fixture 界面，无 LLM 调用）

| 检查 | 实测 |
|---|---|
| 前端单测 | `npm test`：6 files / 22 tests passed；`CanteenReportPage.test.tsx` 8 个用例（G23 新增 3 个：成本目标生成 `?objective=cost` + 基线对比展示、feasible 警告 + 422 错误重试恢复、旧报告对比响应迟到不劫持当前报告） |
| 类型检查 / 构建 | `npm run build`（`tsc -b && vite build`）成功 |
| 本地真实浏览器 E2E | Edge + 临时 SQLite uvicorn + Vite 活栈 `canteen.spec.ts` 4 passed（原 3 个页面流程保持，feasible 报告对比警告；新增成本目标生成 + 3 卡片/10 项公平检查/5 行敏感性/口径与原始 caveats） |
| 1440×900 视觉 | 页面溢出 0；3 卡片、10 项公平检查、5 行敏感性表渲染正常 |
| 390×844 视觉 | 页面溢出 0；敏感性表 `scrollWidth 660 > clientWidth 326` 在 `.canteen-table-scroll` 容器内横向滚动 |
| print 媒体 | 顶栏/历史/动作区/tabs `display:none`；对比卡片 `break-inside: avoid`；表格 `overflow: visible`、`min-width: 0` |
| 后端回归 | G23 后端零改动；CI backend job 通过（沿用 G22 基线 209 passed / 12 deselected、ruff、mypy 118 文件 0 错） |

- 证据：本地 Vitest / 构建 / Playwright 输出与视觉量测（无新增 `eval/reports/g23` 归档，前端 UI 证据为自动化与活栈运行结果）；记录：`../docs/g23/G23-完成记录.md`。
- 口径边界：合成 canteen-800 fixture 前端界面，纯前端改动；不新增模型评测或降本数字，成本目标仍为 G22 的时限内 CP-SAT `feasible` 解（数值随硬件/线程/时限变化），不写真实食堂降本/全局最优；本地活栈为临时 SQLite + uvicorn + Vite（非 Docker compose），打印 CSS 仅 Chromium/Edge 媒体模拟，未做实体打印/跨浏览器打印/PDF-A/无障碍审计；调参重算报告不具备 fixture 快照时对比接口返回 422，前端展示错误与重试而不隐藏边界。

### G24：P1 公开资料校准 + 外部参考（离线确定性评测，无 LLM 调用）

| 检查 | 实测 |
|---|---|
| 公开来源 | 8 个（2026-12-17 访问核验）：采购价公示/监测 3（S01 17 条、S02 14 条、S03 3 条）、菜单价 2（S04 12 条含免费汤、S05 4 条）、带量食谱 2（S06 4 类、S07 6 类）、政策 1（S08 65% 食材占比）；每条含 URL/机构/日期/原文引文 |
| 食材采购价对比 | 34 条公开观测归一化 CNY/kg 后映射 16 个 fixture 食材；16/16 满足 0.5–3.0 倍数量级检查，factor 区间 **0.8333–2.7778**（最低 carrot low、最高 carrot high；rice 1.1538–1.3043、beef 0.9615–1.0671） |
| 菜单成本与预算口径 | 公开正价 0.30–20.00 CNY（非早餐 1.00–20.00，另 1 条免费汤）只并列不判定；fixture 60 道菜单菜食材成本 0.36 / 2.22 / 10.75 CNY（min/median/max）；fixture 人均日预算 **16.96 CNY**、餐标合计 **17.50 CNY**、65% 政策口径隐含营业额下限 **26.10 / 26.92 CNY** |
| 带量食谱克重 | 6 类中 **5/6 重叠**：grain 25–100g、meat_fish 30–120g、egg 40–50g、vegetable 30–230g、dairy 100–200g；tofu **不重叠**（fixture 80–140g vs 公开 50g，成人 vs 学生口径差异如实保留） |
| 评测单测 | `tests/unit/test_g24_public_reference_eval.py` 6 passed（登记校验、归一化、菜单/预算/克重、fixture 不变、CLI 重跑字节一致与 manifest sha256、未知食材拒绝） |
| 后端门禁 | 默认套件 **215 passed / 12 deselected**（G23 209 + G24 6）；e2e-faults 4 passed；ruff 通过；mypy **119** 文件 0 错 |
| 证据确定性 | 两次 `run_evaluation` 输出 summary.json / food_price_comparisons.csv 字节一致；manifest 记录输入 `g24_public_sources.json`（14,332 bytes）与两输出 sha256/bytes 均匹配真实文件 |

- 证据：`eval/reports/g24/summary.json`、`food_price_comparisons.csv`、`manifest.json`；来源登记：`data/reference/g24_public_sources.json`；记录：`../docs/g24/G24-完成记录.md`。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g24_public_reference_eval --out-dir eval/reports/g24`。
- 口径边界：公开资料来自不同地区/日期/单位/部位与加工形态，仅作合成 canteen-800 fixture 的外部量级参考，**不是真实企业食堂采购/经营基线**；`flour→noodles`、整鸡→`chicken_breast`、纯瘦猪肉→`pork_loin` 为近似映射已在 registry note 标注；菜单售价≠食材成本，65% 为湖南高校学生食堂基本大伙政策非企业法定标准；带量食谱为小学/初中午餐而 fixture 为成人企业食堂，重叠/不重叠不是营养或合规验证；G24 不修改 `data/canteen`/`data/fixtures` 或 G22/G23 接口/数字，不写真实食堂降本/真实企业基线/全局最优；来源为访问时点人工摘录，评测运行时离线不联网。

### G25：P1 FR-H-06 库存拍照多模态确认闭环（脚本化 `FakeVisionClient` 证据，非真实 VLM 准确率）

| 检查 | 实测 |
|---|---|
| 视觉合同 / 服务单测 | `tests/unit/test_vision.py` 11 passed：图片 MIME/Base64/大小/魔数守卫失败 422 且不调用视觉/不写库；严格 JSON；未知 food_id/重复合并后 >5000 拒绝不落草稿；重复 grams 求和、confidence 取最小（先四舍五入再比阈值）；低置信度未逐项确认 422 + `food_ids`；跨家庭隔离；放弃幂等/已确认冲突；启动加载已确认批次幂等 |
| 视觉适配器单测 | `tests/unit/test_vision_client_adapter.py` 8 passed（mocked httpx transport：`image_url` data URL、字符串与 text parts 解析、HTTP 非 200/非法负载/异常转 `AIUnavailableError` 503；`Settings.from_env` 读取 `SHIHENG_VISION_API_KEY`/`SHIHENG_VISION_DISABLE_THINKING`；请求携带 `Authorization: Bearer` 与 `chat_template_kwargs={"enable_thinking": false}`） |
| API 集成（真实 FastAPI + 临时 SQLite） | `tests/api/test_inventory_photo_api.py` 10 passed：analyze 201 待确认草稿 + `ai_runs.kind=vision`；默认 `create_app` 将配置的 NVIDIA base URL/model/API key/关闭思考传给默认视觉客户端并完成 analyze（mocked httpx 请求体与 Authorization 断言）；未确认草稿不进入计划（移除 rice 后计划 rice 行 `stock_g=0 / purchase_g=5000`）；确认 rice 800g 后计划 `stock_g=800 / 0<stock_used_g<=800 / stock_left_g=800-stock_used_g / purchase_g<=5000`（2s CP-SAT 选菜不同消耗克重不同：本地 800g，CI 实测 748.4g；测试断言不变量，不锁死具体菜单）；list/get；重启新应用读回库存；discard 幂等；已确认再 discard/confirm 409；未知/跨家庭 404；非法请求 422 无副作用 |
| 迁移 | `tests/integration/test_inventory_photo_migrations.py` 1 passed：Alembic SQLite `0010 → 0011` upgrade、写入两表、downgrade `0010`、re-upgrade |
| 后端门禁 | 默认套件 **245 passed / 12 deselected**（G24 215 + G25 30）；e2e-faults 4 passed；ruff 通过；mypy **123** 文件 0 错 |
| 前端单测 / 构建 | `InventoryPhotoPanel.test.tsx` 7 passed；全前端 **7 files / 29 tests passed**；`npm run build` 成功（87 modules） |
| 本地 Edge 活栈（临脚本化视觉） | Edge + 临时 SQLite uvicorn（注入 `FakeVisionClient`）+ Vite 活栈临时 Playwright spec 1 passed：选 PNG 预览 → 识别中 → 待确认草稿 → 低置信度未确认按钮禁用 → 勾选确认/改克重和保质期 → 确认入库 → API 查 `inventory` 出现 `photo:*` 两条批次（rice 500g、egg 120g） |
| 视觉 / 窄屏 | 1440×900 与 390×844 草稿态、确认后横向溢出均为 0；草稿表单收窄为单列，低置信度勾选与禁用确认按钮可见 |

- 证据：上述测试文件、迁移 `alembic/versions/0011_inventory_photos.py`、完成记录 `../docs/g25/G25-完成记录.md`；无新增 `eval/reports/g25` 归档（无真实图片评测数据）。
- 口径边界：成功路径全部使用**脚本化 `FakeVisionClient` / fixture 图片字节**，只证明协议、状态机、持久化、API 与 UI 闭环，**不是真实视觉模型识别准确率，不构成 FR-E-11 图片评测（G26 已另建 100 张真实照片评测集，见下节）**；本机 Ollama 仅有 `bge-m3` 与 `qwen2.5:7b`，未拉取/验证视觉模型；`OpenAICompatibleVisionClient` 已支持 NVIDIA build.nvidia.com OpenAI-compatible 配置（`SHIHENG_VISION_API_KEY` + `SHIHENG_VISION_DISABLE_THINKING`），自动测试为 mocked transport；2026-12-17 用本机既有 key 做真实 NVIDIA 调用 smoke（Nemotron 3 Nano Omni 对 AI 生成测试图经真实 FastAPI analyze 201，4.45s，egg 100g@0.95、rice 500g@0.9；该图为 AI 生成、非真实冰箱图，不代表准确率）；原始图片不落库（只存 `sha256/mime/bytes`）；迁移 0011 仅 Alembic SQLite 验证，未重建 Postgres 活栈；无账号鉴权按 `household_id` 资源作用域；临时 Playwright spec 未纳入仓库与 CI，Playwright 套件现为 3 spec / 10 tests（G27 追加 1 个 G27 家庭反馈/PDF/公开分享页用例）。

### G26：P1 FR-E-11 真实照片图片评测（100 张 Pexels 真图 + NVIDIA 免费 API 真实评测）

| 检查 | 实测 |
|---|---|
| 真实照片清单 | `data/reference/g26_vision_eval_set.json`：100 张 2026-12-17 访问核验的 Pexels 真实食物照片（初版 13 张试点 + 扩充 37 张 + 扩充 50 张，达到 FR-E-11 50–100 张要求上限）；逐张登记来源页、作者、许可文本（99 张 `Pexels License (page shows Free)` + 1 张页面显示 `Free to use (CC0)`，上传者 Pixabay）、下载 URL、访问日期、场景、期望 food_id、标注说明、sha256、bytes；`dataset_kind=real_photo_pilot`、`asset_origin=public_real_photo`、`ai_generated=false`；图片仅缓存 `eval/cache/g26_pilot/`（`.gitignore` 忽略 `eval/cache/`），不入库分发；覆盖 24/25 个 catalog 食材，`pork_loin` 未找到可靠公开图，未用猪五花/猪排冒充猪里脊 |
| 评测合同/模块 | `src/shiheng/evaluation/g26_vision_eval.py`（`p1-vision-image-eval-v1`）：复用生产 `VISION_SYSTEM`、`build_vision_prompt`、`validate_image_upload`、`parse_vision_extraction` 与重复 food_id 合并（grams 求和、confidence 最小、round 后比阈值、合并后 >5000g 拒绝）；manifest 严格校验、评测前逐张核对 bytes/sha256；单次调用无重试/不额外修 JSON；未知 food_id 整份拒绝按生产严格语义 |
| 单测 | `tests/unit/test_g26_vision_eval.py` 9 passed：清单合同（100 张、唯一 id/文件名/哈希、禁止 AI 生成图、Pexels/CC0 许可校验、覆盖 24/25 且 `pork_loin` 未覆盖）与指标、四类失败与 MAPE、无克重不伪造 MAPE、重复合并、输出确定性/输入不改/manifest 哈希、图片字节/sha256/未知食材 fail closed、人工审核 pending/partial/evaluated 与 reviewer 必填、JPEG 魔数 |
| 真实 NVIDIA 评测（2026-12-17 单次，100 例） | 模型 `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`（关闭 thinking）：**ok 81 / schema_error 15 / unknown_food 4 / api_error 0**；schema 失败率 **0.15**、unknown_food 率 **0.04**、合计无效输出率 **0.19**；食材 micro Precision **0.8404**、Recall **0.6991**、F1 **0.7633**（TP 79 / FP 15 / FN 34）；期望食材 macro F1 **0.723**；集合完全匹配 **69/100 = 0.69**；延迟 mean **4173.7ms** / median **3725.0ms** / P95 **7038ms** / max **13517ms**；低置信度 **1/94 = 0.0106** |
| 真实失败明细 | 15 个 `schema_error`：G26-013/014/017/022/035/038/047/058/059/073/075/095/096/097 为 `invalid JSON from LLM`（14 例，含新增 7 例 G26-058/059/073/075/095/096/097），G26-037 为模型返回 `grams=0` 触发 `VisionExtraction` 校验失败；4 个 `unknown_food`：G26-001（`lime`）、G26-012（`beet/celery/cucumber/lemon/orange/strawberry`）、G26-033（`corn/cucumber`）、G26-048（`avocado`），均因严格合同整份拒绝使图中可识别 catalog 食材也记 FN；无 API 失败 |
| 数量 MAPE / 人工修正率 | 公开照片无称重克重真值：`quantity_metrics.status=not_evaluated`、`labeled_items=0`、`mape=null`；无人工审核：`human_correction.status=pending`、`human_correction_rate=null`，输出 100 行 `human_review_template.csv` 待审；reviewed+reviewer 填写的 CSV 才计算修正率（工具链有单测） |
| 后端门禁 | 默认套件 **254 passed / 12 deselected**（G25 245 + G26 9）；ruff All checks passed；mypy **124** 文件 0 错；无新迁移（最新 0011）、无生产 API/服务/前端改动 |

- 证据：`data/reference/g26_vision_eval_set.json`、`eval/reports/g26/{summary.json,predictions.csv,human_review_template.csv,manifest.json}`、完成记录 `../docs/g26/G26-完成记录.md`。
- 复现：按 manifest 的 `download_url` 下载 100 张图到 `eval/cache/g26_pilot/<image_file>` 并校验 `image_bytes`/`image_sha256`（旧编号 144248/33783/5617 使用页面下载链接的描述性文件名，其余用 `pexels-photo-<id>.jpeg`）；配置 `SHIHENG_VISION_BASE_URL/MODEL/API_KEY/DISABLE_THINKING` 后运行 `.\venv\Scripts\python.exe -m shiheng.evaluation.g26_vision_eval --out-dir eval/reports/g26`。
- 口径边界：100 张 Pexels 公开真实照片达到 FR-E-11 的 50–100 张要求上限，**仍不是真实冰箱现场/企业准确率**；单次采样不估置信区间；100 例中 14 例严格 JSON 解析失败、1 例 grams=0 校验失败、4 例 unknown_food 整份拒绝是本次真实观察，未重试/清洗输出刷分；公开图无称重真值与人工逐张审核，**MAPE 与人工修正率保持未评估**；99 张 Pexels License/Free + 1 张页面显示 Free to use (CC0)，图片不随仓库分发；未安装本地视觉模型，只调用 NVIDIA 免费 API。

### G28：P1 视觉输出解析鲁棒性与未知食材过滤（G26 后续增强，独立 100 图真实评测快照）

| 检查 | 实测 |
|---|---|
| 生产合同 | `parse_vision_extraction` 从首个 `{` 用 `JSONDecoder.raw_decode` 提取首个完整 JSON 对象（容忍尾随额外 `}`、重复对象、markdown fence）；`_close_truncated_json_object` 仅在字符串外括号栈可平衡时补缺失尾部闭合符，不改写字段/逗号/字符串；`VisionExtraction`/`VisionItem` 仍 `extra="forbid"`、`grams (0,5000]`、`confidence [0,1]` 严格校验；`aggregate_vision_extraction` 忽略单个 catalog 外 `food_id` 并记录排序去重 `unknown_food_ids`，全未知且无已知 catalog 食材仍 `AIOutputInvalidError` 且不写草稿/AI run；空 `items` 允许空草稿；重复已知食材 grams 求和、confidence 最小、合并后 >5000g 拒绝 |
| 持久化/API/前端 | `InventoryPhotoDraft.unknown_food_ids: list[str] = Field(default_factory=list, max_length=20)`（旧 JSON payload 缺字段自动补 `[]`，无新迁移）；`InventoryPhotoService.analyze` 使用共享聚合并将 `unknown_food_ids` 写入草稿与 `AIRun.output`；`InventoryPhotoPanel` 在草稿含未知食材时展示 `role="note"` 提示「已忽略 N 项食材库外食材：ids。如需纳入库存，请重新拍照或手动添加。」 |
| 单测/门禁 | G28 相关 26 passed（`test_vision.py` 16、`test_g28_vision_eval.py` 1 个参数化测试、`test_g26_vision_eval.py` 9）；默认后端全量 **261 passed / 12 deselected**；e2e-faults **4 passed**；ruff `All checks passed`；mypy **125** 文件 0 错；前端 **12 files / 40 tests passed** + `npm run build` 成功（92 modules） |
| G28 独立评测模块 | `src/shiheng/evaluation/g28_vision_eval.py`（`p1-vision-robustness-eval-v1` / `g28-vision-robustness-v1`）：复用 G26 manifest、图片缓存、生产 prompt/上传守卫与 NVIDIA 单次调用，不覆盖 G26 报告；记录 `ignored_unknown_food_cases/ids_total`、case status、micro/macro/精确匹配/低置信度/延迟、MAPE `not_evaluated/null`、人工修正率 `pending/null`、输入输出 sha256/bytes |
| 真实 NVIDIA 评测（2026-12-17 单次，100 例） | 模型 `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`（关闭 thinking、单次无重试）：**ok 100 / schema_error 0 / unknown_food 0 / api_error 0**，无效输出率 0.0；忽略未知食材 **7 例 / 21 项**（G26-012/013/033/037/048/073/075）；食材 micro Precision **0.7609**、Recall **0.9292**、F1 **0.8367**（TP 105 / FP 33 / FN 8）；macro F1 **0.7964**；集合完全匹配 **79/100 = 0.79**；低置信度 **1/138 = 0.0072**；延迟 mean **3972.3ms** / median **3810.5ms** / P95 **6112ms** / max **8013ms** |
| 数量 MAPE / 人工修正率 | 与 G26 同口径：无称重克重真值 `quantity_metrics.status=not_evaluated`、`mape=null`；无人工审核 `human_correction.status=pending`、`human_correction_rate=null`（不伪造） |

- 证据：`eval/reports/g28/{summary.json,predictions.csv,manifest.json}`、`tests/unit/test_g28_vision_eval.py`、完成记录 `../docs/g28/G28-完成记录.md`；G26 报告 `eval/reports/g26/` 保持不变。
- 复现：`.\.venv\Scripts\python.exe -m shiheng.evaluation.g28_vision_eval --manifest data/reference/g26_vision_eval_set.json --images-dir eval/cache/g26_pilot --out-dir eval/reports/g28`（缓存 100 张真实图需先按 G26 manifest 核对 sha256；API key 通过 `SHIHENG_VISION_API_KEY` 进程环境注入，不写入仓库/证据）。
- 口径边界：**G28 是同一 100 张 Pexels 公开真图的独立单次快照，不是企业现场/真实冰箱准确率，单次采样不估计置信区间**；模型输出非确定性，本轮 ok 100 不代表 G26 的 14 例 `invalid JSON`/1 例 `grams=0` 都被解析器修复，G28 与 G26 指标差值同时包含采样波动与解析/聚合行为变化，**不能当作纯解析收益**；G28 本轮 5 例 ok 但为空 items（G26-085/097/098/099/100）按既有生产合同合法、相对期望计 FN，不改成错误；未知食材逐项忽略不进入预测/库存；`pork_loin` 仍缺可靠公开图（覆盖 24/25）；未安装本地视觉模型，只调用 NVIDIA 免费 API；G28 仅新增前端提示，未重跑本地浏览器视觉矩阵。

### G29：剩余 P1 外部真实数据联网补充（Nutrition5k 称重子集 + pork_loin 公开图，独立外部评测）

| 检查 | 实测 |
|---|---|
| 外部来源登记 | `data/reference/g29_external_sources.json` 登记 4 个公开称重数据集（Nutrition5k 采用；ECUSTFD、FLIC、SimpleFood45 因许可/下载/任务口径未采用并记录原因）与 5 个公共机构/公司食堂公开采购/带量菜单来源（沈阳铁西、沈阳沈北、中山商务局、贵州锦屏昌瑞、阜新纪检保障中心）；明确仅作公共食堂参考，**不是真实企业历史消耗/浪费/现场降本实验**；2 个未解决项 `enterprise_canteen_baseline`、`human_review_g26_g28` 保持未评估/待人工 |
| Nutrition5k 称重子集 | `data/reference/g29_nutrition5k_weighed_subset.json`（CC BY 4.0）：从 5,006 个真实餐盘中按单食材 + catalog 精确映射 + 30–800g + overhead depth 分割确定性抽 10 类 ×2 = **20 张 640×480 PNG**（apple/broccoli/carrot/egg/mushroom/potato/rice/yogurt/tomato/sweet_potato，各 2 张）；元数据逐食材称重克重；人工看图排除 tofu（配菜未入元数据）以 yogurt 替换；全量 181.4GB tar 未下载，图片仅本地 gitignored 缓存 |
| pork_loin 公开图 | `data/reference/g29_pork_loin_public_images.json`：2 张 Wikimedia Commons 生猪肉里脊真图——Poledwiczka_wieprzowa.JPG（Julo，Public domain，800×600 预览）与 Schweinefilet-1.jpg（Rainer Zenz，CC BY-SA 3.0/GFDL，960×536 预览）；非猪五花/带骨猪排/熟食；本地直连 upload 超时，使用搜索镜像预览缓存并记录来源页/作者/许可/镜像 URL/sha256/bytes；无称重真值 |
| G29 评测模块 | `src/shiheng/evaluation/g29_external_supplement_eval.py`（`p1-external-supplement-eval-v1` / `g29-external-supplement-v1`）：严格 Pydantic manifest、调用前校验本地图片 sha256/bytes/MIME 魔数、复用生产 prompt/上传守卫/G28 解析聚合、NVIDIA 免费 API 单次无重试；称重与 pork_loin 分节统计；quantity 只对命中同一 food_id 的样本算 MAPE/MAE 并同时报告 `coverage_rate/unmatched_cases`（不隐藏未命中、不伪造 imputed 误差）；输出 `eval/reports/g29/{summary.json,predictions.csv,manifest.json}`；不改 G26/G28、无生产 API/迁移/前端改动 |
| 称重子集真实评测（2026-12-17 单次，20 例） | 模型 `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`（关闭 thinking、无重试）：**ok 20 / schema_error 0 / unknown_food 0 / api_error 0**；micro Precision **0.9474**、Recall **0.9**、F1 **0.9231**（TP 18 / FP 1 / FN 2）；macro F1 **0.88**（8 类 1.0、potato 0.8、sweet_potato 0.0）；集合完全匹配 **18/20 = 0.9**；低置信度 0/19；延迟 mean **5001.1ms** / median **4818.5ms** / P95 **6205ms** / max **9394ms** |
| 称重数量指标（matched-only） | 标注 20 / 匹配 18 / 未匹配 2 / 覆盖率 **0.9**；MAPE **184.07%**、MAE **115.333g**、median APE **83.5%**、max APE **1462.5%**（G29-W-013 真实 32g 米饭预测 500g；G29-W-019 sweet_potato 空 items，G29-W-020 sweet_potato 误判 potato）；**表明当前单视角克重估计误差很大，不能写成可靠克重识别**；人工修正率 `not_claimed/null` |
| pork_loin 补充真实评测（2 例） | ok 2 / schema 0 / unknown 0 / api 0；micro P/R/F1 **0.5**（TP1/FP1/FN1）、精确匹配 **1/2**；`G29-P-001` 预测 `pork_loin 1000g@0.95` 正确，`G29-P-002` 白盘生猪里脊误判 `salmon 300g@0.95`；无称重真值 `quantity_metrics.status=not_evaluated/mape=null`，人工修正率 `pending/null`；说明 pork_loin 公开图缺口在评测集层面已补，但类别识别仍有明显误判 |
| 仍不能联网解决 | 真实企业食堂历史采购/消耗/浪费与现场降本对照实验（公开招标/带量菜单仅公共食堂参考，G22/G24 仍是合成 fixture + 公开量级参考）；G26/G28 人工逐张审核（需真实 reviewer，人工修正率保持 `pending/null`；G26/G28 的 MAPE 仍 `not_evaluated/null`，G29 不回填） |
| 门禁 | G29 相关 2 passed；默认后端 **263 passed / 12 deselected**；e2e-faults **4 passed**；ruff `All checks passed`；mypy **126** source files 0 错；前端本轮零改动（沿用 G28 12 files / 40 tests + build） |

- 证据：`data/reference/g29_{external_sources,nutrition5k_weighed_subset,pork_loin_public_images}.json`、`eval/reports/g29/{summary.json,predictions.csv,manifest.json}`、`tests/unit/test_g29_external_supplement_eval.py`、完成记录 `../docs/g29/G29-完成记录.md`；G26/G28 报告原样保留。
- 复现：按 manifest 将 20 张 Nutrition5k overhead 图与 2 张 pork_loin 预览图缓存到 `eval/cache/g29_external/` 并核对 sha256，配置 `SHIHENG_VISION_*` 后执行 `.\.venv\Scripts\python.exe -m shiheng.evaluation.g29_external_supplement_eval --out-dir eval/reports/g29`（API key 只走进程环境，不写入仓库/证据）。
- 口径边界：**G29 是独立外部补充评测，不修改 G26/G28**；Nutrition5k 为固定机位俯视餐盘、偏西式单食材、仅 20 张单次采样，pork_loin 仅 2 张镜像预览图且无称重真值；不能写成企业现场准确率、通用视觉准确率、真实企业基线或人工审核结果；未安装本地视觉模型，只调用 NVIDIA 免费 API。

### G30：剩余 P1 真实数据缺口的公开 external proxy 补充（FPB 称重 + MT-Bench 一致性 + Food Waste 结构化基线）

| 检查 | 实测 |
|---|---|
| 外部来源登记 | `data/reference/g30_external_proxy_sources.json` 登记 3 个公开数据集：FPB（CC BY-NC 4.0，14,083 图/138 类，每图 bbox+克重，受控实验室中亚菜）、MT-Bench Human Judgments（CC BY 4.0，3,355 人类投票/2,396 唯一 pair + 2,400 gpt4_pair）、AI-ServicesBB Food Waste（CC BY 4.0，375 张餐后照片/16 receipt/train 12 + test 4/75 食材行）；`not_substitutable` 明确 4 项仍不可替代：`enterprise_canteen_baseline`、`human_review_g26_g28`、`g12_human_ratings`、`real_household_feedback_share` |
| FPB 称重子集 | `data/reference/g30_fpb_weighed_subset.json`：仅用 train 分割（test 标签隐藏），按确定性规则抽 catalog 精确同名 broccoli(17)/egg(44)/rice(107) × small/average/big 独立份量各 1 张 = **9 张真实照片**——broccoli 78/137/208g、egg 45.8/89.4/135.2g、rice 46.6/95.3/143.0g；`potato`（weight=-1）、`salmon`（多行且含 -1）、`spinach`（train 缺失）未纳入；人工看图确认 broccoli 图内混有菜花（FPB 只标 broccoli 克重），为混合蔬菜混淆项；图片仅本地 gitignored 缓存，仓库只登记来源 URL/标签与图片指纹 |
| MT-Bench 派生代理 | `data/reference/g30_mt_bench_proxy.json`：按精确同向配对键 `(question_id, model_a, model_b, turn)`（不交换 model_a/model_b）对齐 1,232 个共同 pair，`tie (inconsistent)` 归一为 tie；all human majority vs GPT-4 exact **843/1232 = 68.43%**、非平局 **659/757 = 87.05%**；expert-only 1,049 pair exact **67.40%**（707）、非平局 **85.82%**（557/649）；raw human votes matched 1,751 exact **67.33%**（1,179）、非平局 **85.60%**（957/1,118）；**仅作 LLM judge 与人类一致性代理参考，不是食衡 RAG 回答评测或 G12 真实人工评分** |
| Food Waste 派生基线 | `data/reference/g30_food_waste_baseline.json`：按 `bonid` 去重 16 receipt；`served_grams=sum(Gewicht_Teller)`、`returned_grams=sum(Menge_Rückläufer)`；供餐均值 **351.875g**、退回均值 **103.125g**、退回率均值 **29.30%**（中位 29.95%，范围 6.18%–54.76%，加权 29.31%）；train 12 均值 30.61%、test 4 均值 25.36%；test 的 `Gewicht_nachher` 全为 0（不当作退回量）；**未调用视觉模型做图片预测，仅作餐后剩餐量级参考，不是真实企业基线或现场降本实验** |
| G30 评测模块 | `src/shiheng/evaluation/g30_external_proxy_eval.py`（`p1-external-proxy-eval-v1` / `g30-external-proxy-v1`）：严格 Pydantic manifest/registry/派生基线校验；FPB 复用 G29 的图片 sha256/bytes/MIME 魔数守卫、生产 prompt/上传契约与 G28 解析聚合，NVIDIA 免费 API 单次无重试；含 `prepare-mt-bench`、`prepare-food-waste`、`run` 子命令；输出 `eval/reports/g30/{summary.json,predictions.csv,manifest.json}`；不改 G26/G28/G29、无生产 API/迁移/前端改动 |
| FPB 真实评测（2026-12-18 单次，9 例） | 模型 `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`（关闭 thinking、无重试）：**ok 9 / schema_error 0 / unknown_food 0 / api_error 0**；micro Precision **0.75**、Recall **1.0**、F1 **0.8571**（TP 9 / FP 3 / FN 0）；macro F1 **1.0**、集合完全匹配 **6/9 = 0.6667**；3 个 FP 全部是 broccoli 图同时预测 `cabbage`（菜花干扰，3 个 broccoli 样本 exact-set 均不匹配），egg 与 rice 各 3/3 正确；低置信度 0/12；延迟 mean **6274.2ms** / median **5103.0ms** / P95 **15046.0ms** / max **15046.0ms** |
| FPB 克重（matched-only） | 匹配覆盖 9/9 = **1.0**；MAPE **207.96%**、MAE **168.678g**、median APE **74.36%**、max APE **972.96%**（46.6g rice 预测 500g，三张 rice 均预测 500g；egg APE 9.17/11.86/26.04%；broccoli 74.36/27.01/75.96%）；**再次表明当前单视角视觉克重估计误差很大，不能写成可靠克重识别**；人工修正率 `not_claimed/null`（G26/G28 仍 `pending/null`，G26/G28 MAPE 仍 `not_evaluated/null`） |
| 门禁 | G30 相关 **5 passed**；默认后端 **268 passed / 12 deselected**；e2e-faults **4 passed**；ruff `All checks passed`；mypy **127** source files 0 错；前端本轮零改动（沿用 G28 12 files / 40 tests + build） |

- 证据：`data/reference/g30_{external_proxy_sources,fpb_weighed_subset,mt_bench_proxy,food_waste_baseline}.json`、`eval/reports/g30/{summary.json,predictions.csv,manifest.json}`、`tests/unit/test_g30_external_proxy_eval.py`、完成记录 `../docs/g30/G30-完成记录.md`；G26/G28/G29 报告原样保留。
- 复现：按 manifest 缓存 9 张 FPB train 图到 `eval/cache/g30_external/fpb/images/` 并核对 sha256；派生 JSON 可由本地 parquet 缓存用 `prepare-mt-bench` / `prepare-food-waste` 重算（pandas/pyarrow 不加入运行依赖）；配置 `SHIHENG_VISION_*` 后执行 `.\.venv\Scripts\python.exe -m shiheng.evaluation.g30_external_proxy_eval run --out-dir eval/reports/g30`（API key 只走进程环境，不写入仓库/证据）。
- 口径边界：**G30 是独立 external proxy 包，不修改 G26/G28/G29**；FPB 为 CC BY-NC 4.0 受控实验室中亚菜照片、仅 9 个独立份量单次采样、仅覆盖 broccoli/egg/rice 三类且 broccoli 混有菜花；MT-Bench/Food Waste 都是派生代理参考而非食衡 RAG、企业基线或人工审核结果；未安装本地视觉模型，只调用 NVIDIA 免费 API。

### G31：剩余 P1 四类真实数据缺口的临时公开代理包（先用公开数据，后期人工/企业数据替换）

| 检查 | 实测 |
|---|---|
| 临时状态与来源登记 | `data/reference/g31_public_proxy_sources.json` 登记 5 个在用公开数据源（Principato 2023 意大利企业食堂公开聚合、January Food Benchmark、RAGTruth test、HealthCLBench、Food.com 用户-菜谱交互），3 个考虑未用来源（Wiley Supporting Information S2 原始 XLSX 下载 HTTP 403、ScienceDB 拍照编码食物浪费数据集限制性获取、FoodSense），4 类缺口均为 `temporary_proxy_in_use_until_*` 且 `real_data_status=pending`、`real_data_replacement_required=true`；不会把公开代理写成真实验收 |
| 食堂历史消耗/成本代理 | `data/reference/g31_canteen_history_cost_proxy.json`：意大利食品公司职工食堂（Felsinea Ristorazione，约 490 餐/工作日、餐价约 5 欧元，2018-04-09 至 2019-12-21 每天 Winnow 数字测量）公开聚合值——基线约 50 kg/日、2018 均值 37.37 kg/日、2019 均值 30.52 kg/日（总 12,581.91 kg / 均值 33.20 kg/日）；waste/sales 2.9% → 2018-12 1.2% → 2019-12 0.6%；plate kg/cover 0.0526 → 0.0235，preparation kg/cover 0.0424 → 0.0124；派生 2019 日均垃圾较 2018 −18.33%、较基线 −38.96%，waste/sales 相对 −79.31%；**示意算术**日均营业额 2,450 欧元、浪费成本 71.05 → 14.70 欧元/日（−56.35 欧元/日，非企业审计财务、非因果对照实验） |
| G26/G28 人工审核参考包 | `data/reference/g31_human_review_proxy.json`（JFB，仓库 LICENSE 实查 MIT；公开 CSV 未见单独数据许可）：1,000 张真实图片、1,000 唯一 image_id、831 meal_name，人工校验最终 meal/ingredients/macros 标注——食材数 mean 5.05 / median 5 / p25 4 / p75 6 / min 1 / max 15，热量 mean 480.01 / median 452.85 kcal（min 36 / max 2,428.7），宏量均值 carbs 40.89 / protein 27.25 / fat 23.42g；5,052 次食材提及、877 个唯一食材（olive oil 136、lettuce 127、cheese 114、tomato 109、avocado 78）；公开 CSV 无 AI 原始输出/修正前后配对/逐图修正标记，`correction_flags_available=false`、`human_correction_rate=null`，**G26/G28 仍 `pending/null`** |
| G12 人工评分代理锚点 | `data/reference/g31_g12_human_rating_proxy.json`：RAGTruth test 2,700 条英文专家二分类幻觉标注——943 含幻觉（34.93%，evident conflict 469 / baseless 638 / both 164），good 2,675 / incorrect_refusal 24 / truncated 1，Data2txt 64.33%（579/900）、QA 17.78%（160/900）、Summary 22.67%（204/900），MIT；HealthCLBench 1,103 案例 / 328 clusters / 4,931 条医学审核 rubric（P0 1,028 / P1 3,648 / P2 255，positive 3,741 / negative 1,190 = 24.13% 负向；复杂上下文 545、碎片化 305、其他 107、冲突 81、杂乱 65），dataset card 报告 70 人医学团队标注修订与 25% 质控 / 10% 验收抽样，CC BY-NC-SA 4.0（非商用）；**两者都不是 G12 五维 1–5 人工评分，G12 Spearman 仍 `awaiting_human_ratings/null`** |
| 家庭反馈/分享代理 | `data/reference/g31_household_feedback_proxy.json`（Food.com 公开 HF 镜像子集，原数据来自 UCSD/Kaggle research dataset，镜像卡未声明单独许可，仓库仅保留派生统计与指纹）：698,901 条交互 / 25,076 用户 / 160,901 菜谱，日期 2000-02-25 至 2018-12-19；星级 0:16,957 / 1:3,341 / 2:6,852 / 3:25,781 / 4:127,402 / 5:518,568；有效评分 681,944（0 星不计），4–5 星 645,970 = **94.72%**、5 星 518,568 = **76.04%**、有效均值 4.688，0 星行占 2.43%；用户交互 mean 27.87 / median 6 / P95 92 / max 6,437；**无分享行为，`share_usage_events=null`，不是真实家庭反馈** |
| G31 评测模块 | `src/shiheng/evaluation/g31_public_proxy_pack.py`（`p1-public-proxy-pack-v1` / `g31-public-proxy-pack-v1`）：运行时仅用标准库读取 5 个 G31 参考 JSON，校验 4 类缺口临时状态和原报告 G12/G26/G28 仍 pending/null，计算派生指标并输出 `eval/reports/g31/{summary.json,manifest.json}`；含 `prepare-jfb`、`prepare-g12`、`prepare-household`（动态 import pandas/pyarrow，不加入运行依赖）；不修改 G12/G26/G28/G29/G30 原报告、无生产 API/迁移/前端改动 |
| 原报告保护与不变量 | `summary.existing_reports_status` 记录 G12 `judge_calibration.json`、G26/G28 `summary.json` 的 sha256 并核对仍为 `awaiting_human_ratings` / `pending` / `not_evaluated` / `null`（`all_pending=true`）；`invariants.passed=true`，四类真实数据缺口均保持 `status=pending` 且 `temporary_proxy_active=true` |
| 门禁 | G31 相关 **5 passed**；默认后端 **273 passed / 12 deselected**；e2e-faults **4 passed**；ruff `All checks passed`；mypy **128** source files 0 错；前端本轮零改动（沿用 G28 12 files / 40 tests + build） |

- 证据：`data/reference/g31_{public_proxy_sources,canteen_history_cost_proxy,human_review_proxy,g12_human_rating_proxy,household_feedback_proxy}.json`、`eval/reports/g31/{summary.json,manifest.json}`、`tests/unit/test_g31_public_proxy_pack.py`、完成记录 `../docs/g31/G31-完成记录.md`；G12/G26/G28/G29/G30 报告原样保留。
- 复现：原始外部文件仅缓存在本地 gitignored `eval/cache/g31_external/`（JFB `food_scan_bench_v1.csv`、RAGTruth test parquet、HealthCLBench CSV、Food.com 交互 parquet），三个 `prepare-*` 子命令需本地 pandas/pyarrow 且不下载数据；配置就绪后执行 `.\.venv\Scripts\python.exe -m shiheng.evaluation.g31_public_proxy_pack run --out-dir eval/reports/g31` 即可重建摘要与 manifest（不调用任何外部 API）。
- 口径边界：**G31 只是四类真实数据缺口的第一阶段临时代理包，不是真实验收结果**；意大利单企业食堂公开聚合值不是食衡/中国企业基线或因果降本，JFB 没有 G26/G28 修正标记，RAGTruth/HealthCLBench 不是 G12 五维人工评分，Food.com 不是真实家庭或分享使用；G29/G30 外部代理报告与结论原样保留，真实企业历史消耗/成本与现场降本、G26/G28 人工逐张审核、G12 真实人工评分、真实家庭反馈/分享使用仍为 `pending`，后期必须替换。

### G32：P1 MinIO 对象存储接入（库存拍照原图持久化与读取）

| 检查 | 实测 |
|---|---|
| 端口与适配器 | `application/ports.py` 新增 `ObjectStorage`（`put(key, data, *, content_type)` / `get(key) -> bytes \| None` / `delete(key)`）；`infrastructure/object_storage.py` 新增 `MinioObjectStorage`（`minio>=7.2,<8`，仅在 `SHIHENG_OBJECT_STORAGE_BACKEND=minio` 时构造，`ensure_bucket` 支持重试并容忍 `BucketAlreadyOwnedByYou/BucketAlreadyExists`，`put_object` 写精确字节与 Content-Type，`get_object` 缺失对象 `NoSuchKey/NoSuchObject/NoSuchBucket` 返回 `None` 并始终 close/release_conn，其余连接/权限异常统一 `StorageUnavailableError` → API 503 `STORAGE_UNAVAILABLE`） |
| 原图持久化与生命周期 | `InventoryPhotoDraft` 新增可选 `image_object_key`（旧 payload 默认 `null`、无新迁移）；`analyze` 在调用视觉模型前把通过 MIME/大小/魔数校验的原图按 `inventory-photos/{draft_id}.{png\|jpg\|webp}` 写入对象存储（唯一键、不跨家庭共享），视觉/解析失败或草稿写库失败时 best-effort 删除已存对象且不留下草稿/AI run/库存/确认批次；`discard` 成功把草稿标为 `discarded` 后再 best-effort 删除已存原图；`confirmed` 草稿保留原图供审计/追溯 |
| 读取入口与安全 | 新增 `GET /api/v1/households/{household_id}/inventory-photos/{draft_id}/image`：复用 `get_draft` 的 `household_id` 作用域（跨家庭/未知草稿 404，不泄露其它家庭草稿），读取后校验 SHA-256 必须等于草稿 `image_sha256`（篡改/对象缺失分支分别 404/503），响应原 `image_mime` 并带 `Cache-Control: private, no-store` 与 `X-Content-Type-Options: nosniff`；`image_object_key=null` 的旧草稿返回 404，重启后从 DB payload 恢复 `image_object_key` 可继续读取 |
| 配置与兼容 | `Settings` 新增 `SHIHENG_OBJECT_STORAGE_BACKEND`（默认 `disabled`，支持 `minio`，未知值启动报错）、`SHIHENG_MINIO_ENDPOINT`（默认 `localhost:9000`）、`SHIHENG_MINIO_ACCESS_KEY/SECRET_KEY/BUCKET`、`SHIHENG_MINIO_SECURE`；`create_app(..., object_storage=...)` 支持测试注入；未配置对象存储时保持 G25 旧行为（不调用存储、`image_object_key=null`、不改变 draft/confirm/discard 语义） |
| Compose 部署 | `docker-compose.yml` 新增 `minio` 服务（MinIO 官方镜像已于 2026-09 从 Docker Hub/Quay 下架，使用 Pigsty 维护的 drop-in 社区镜像 `pgsty/minio:RELEASE.2026-08-04T00-00-00Z@sha256:b6bfe7239bfc83fb90d31612d9704d86039dd714f7904b3f1ad68f211e602372`，`server /data --console-address ":9001"`，API 9002 / Console 9003，持久卷 `miniodata`），api `depends_on` minio 并配置 `SHIHENG_OBJECT_STORAGE_BACKEND=minio`/endpoint `minio:9000`/bucket `shiheng`；`pyproject.toml` 的 `api` extra 新增 `minio>=7.2,<8`；Dockerfile 无需改动（`pip install ".[api]"` 自动包含） |
| 验证证据 | 单测/API 新增 **12 个**：`tests/unit/test_object_storage.py` 5（ensure_bucket 幂等/竞态、ensure_bucket 重试失败、put 精确字节与异常映射、get/close/缺失/失败、delete 幂等与失败）；`tests/api/test_inventory_photo_object_storage.py` 7（存原图+读回+安全头+跨家庭 404、disabled 旧行为、put 失败不调用视觉且无草稿/AI run、视觉失败清理原图无状态残留、重启读回+篡改 503+缺对象 404+未配置存储 503、discard 删除原图、未知 backend 启动拒绝）；真实对象存储验证：MinIO 官方镜像下架后先用 `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` 本机实测（`MinioObjectStorage` + 真实 FastAPI/SQLite）：40 字节 PNG 写入 bucket、`GET /image` 200 精确字节、重启应用后仍可读、`discard` 后对象删除且 `GET` 404，结束后 bucket 清空（0 objects）；Compose 使用同一镜像并固定 digest，`docker compose config --quiet` 通过；CI 实测：run 50216874254 的 `e2e-live`/`ui-e2e` 在 `Start stack (docker compose)` 因 `minio/minio` 拉取被 `pull access denied` 失败（Docker Hub 官方仓库已下架），提交 `01e444c` 改用 `pgsty/minio` 后 run 50217764809 四 job 全绿（backend / frontend / e2e-live / ui-e2e，真实 Postgres+MinIO+API+web Compose 活栈启动并跑通全量 E2E） |
| 门禁 | G32 相关 **12 passed**；默认后端 **285 passed / 12 deselected**；e2e-faults **4 passed**；ruff `All checks passed`；mypy **129** source files 0 错；前端本轮零改动（沿用 G28 12 files / 40 tests + build） |

- 证据：`src/shiheng/infrastructure/object_storage.py`、`tests/unit/test_object_storage.py`、`tests/api/test_inventory_photo_object_storage.py`、`docker-compose.yml`、完成记录 `../docs/g32/G32-完成记录.md`。
- 口径边界：G32 只把库存拍照原图持久化到 MinIO 对象存储并校验读取，不是生产级内容审核/CDN/多副本/跨区域容灾；`discard` 的删除是 best-effort（存储暂不可用时草稿仍成功转为 `discarded`，对象可能残留待后续清理）；本地真实验证与 Compose 均使用 Pigsty 社区镜像（官方 `minio/minio` 已于 2026-09 下架，非 MinIO 原厂发布，接口/启动命令兼容），未在本机重建 Postgres+MinIO 完整 Compose 活栈；完整 Compose 活栈已由 GitHub Actions run 50217764809 的 `e2e-live`/`ui-e2e` 验证通过；无账号鉴权，仍按 `household_id` 资源作用域。

### G33：剩余 P1 四类真实数据缺口的扩大公开临时代理包（更多可公开下载/公开聚合数据，后期仍需真实数据替换）

| 检查 | 实测 |
|---|---|
| 临时状态与来源登记 | `data/reference/g33_public_proxy_sources.json` 登记 5 个 G33 新增在用公开代理（Latvian 学校食堂称重微数据、Orr & Goossens 2024 企业食堂案例聚合、FoodNExTDB EWR 基准聚合、SummEval 人工多维评分原始发布、OLIO 食物分享平台聚合）与 4 个考虑未用来源（UK ReShare 858509 职场食堂 RCT、FoodNExTDB 全量研究许可包、FLIC 托盘前后称重图、MealRec 交互矩阵）；4 类缺口均保持 `temporary_proxy_in_use_until_*` 且 `real_data_status=pending`，保留 G31 已用代理 dataset ids，不改写 G12/G26/G28/G31 原报告 |
| 企业食堂基线/现场降本代理 | `data/reference/g33_canteen_field_proxy.json`：Latvian 4 校 Grades 1–7 直接称重原始微数据（Zenodo 18441715，CC BY 4.0，2023-12-11 至 12-15，5,751 餐次）——供餐 1,699,820.5 g、浪费 262,308.5 g → **15.43%**、**45.61 g/学生**；Grades 1–4 16.79% / 49.49 g（3,329 人），Grades 5–7 13.58% / 40.28 g（2,422 人）；四校 12.71%–17.56%、38.83–52.77 g/学生；原表 School 2 分年级人均行与其 students 行不一致（表给 80.40/36.84，重算 57.81/44.05），模块按原始 grams/students 重算并记录 2 条 validation note；Orr & Goossens 2024 Sustainability 16(2),785 企业食堂公开聚合：2 家企业食堂、最多 1,800 人/日、6 个月、7 项措施，浪费减少 **46%**、保留 343 kg、>450,000 kcal、净经济效益 >15,500 欧元、>31 t CO2eq、213 mPt PEF（派生约 **45.19 EUR/kg**、**1,311.95 kcal/kg**）；均为外部公开代理，非食衡/中国企业基线或现场实验 |
| G26/G28 人工逐张审核代理 | `data/reference/g33_human_review_proxy.json`：FoodNExTDB（CVPR 2025 Workshops）公开基准聚合——9,263 张食物图、7 位营养专家、50,000+ 标注、10 类/62 子类/9 烹饪方式（100 名参与者约 14 天）；论文 EWR 表 6 个 VLM：最佳 Gemini 70.16（Category 85.79 / +Subcategory 74.69 / +CookingStyle 50.00），Claude 65.86、ChatGPT 64.32、Moondream 54.71、LLaVA 47.00、DeepSeek 34.04，均值 56.02；最佳模型期望缺口 Average 29.84%、CookingStyle 50.00%、Category 14.21%；Gemini 单产品 EWR 94.52（缺口 5.48%）、多产品 82.18（17.82%）；**仅用论文公开表、未下载研究许可全量包，`human_correction_rate=null`，不是 G26/G28 逐张人工修正率** |
| G12 人工评分代理 | `data/reference/g33_g12_human_rating_proxy.json`：SummEval 原始人工标注（MIT 仓库，1,600 条摘要 = 100 文章 ×16 模型，每条 3 专家 + 5 众包，4 维 1–5 分，共 **51,200** 个维度评分）；整体专家均值 **4.13** / 众包 **3.83**（差 −0.31），逐样例组均值绝对差 1.05；pairwise exact/within-1：专家 60.41%/88.41%、众包 65.61%/87.93%；各维专家/众包均值 coherence 3.41/3.81、consistency 4.66/3.82、fluency 4.67/3.72、relevance 3.78/3.95；**不是食衡 50 条 RAG 回答五维人工评分，G12 仍 `awaiting_human_ratings`/Spearman `null`** |
| 家庭反馈/分享代理 | `data/reference/g33_household_sharing_proxy.json`：OLIO 点对点食物分享平台公开聚合（Nature Communications 2020，DOI 10.1038/s41467-020-14899-5）——2017-04 至 2018-10（19 个月）>170,000 条食物 listing、>30,000 活跃用户、~60% 被领取、91±1 t 分流、£720–750k 零售价值、避免 87–156 t CO2eq；派生约 8,947.37 listing/月、5.67 listing/用户、102,000 被领取、0.535 kg/listing、£4.24–4.41/listing、4,789.47 kg/月；**无食衡家庭分享链接事件，`share_link_events_for_shiheng=null`**；G31 Food.com 反馈代理继续保留 |
| G33 评测模块与原报告保护 | `src/shiheng/evaluation/g33_public_proxy_expansion.py`（`p1-public-proxy-expansion-v1` / `g33-public-proxy-expansion-v1`）：纯标准库 `run` 读取 5 个 G33 参考 JSON，校验 4 类缺口临时状态与参考包边界，输出 `eval/reports/g33/{summary.json,manifest.json}`；manifest 记录 5 个输入参考 JSON 与 summary 的 sha256/bytes，summary 记录 G12/G26/G28/G31 上游报告 sha256/bytes 且单测断言运行前后不改写；`prepare-canteen` 动态 import openpyxl（不加入运行依赖）、`prepare-g12` 读原始 JSONL、`prepare-human-review`/`prepare-household` 可无外部依赖重建参考 JSON；无生产 API/迁移/前端改动 |
| 门禁 | G33 相关 **12 passed**；默认后端 **297 passed / 12 deselected**（G32 285 + G33 12）；e2e-faults **4 passed**；ruff `All checks passed`；mypy **130** source files 0 错；前端本轮零改动（沿用 G28 12 files / 40 tests + build） |

- 证据：`data/reference/g33_{public_proxy_sources,canteen_field_proxy,g12_human_rating_proxy,human_review_proxy,household_sharing_proxy}.json`、`eval/reports/g33/{summary.json,manifest.json}`、`tests/unit/test_g33_public_proxy_expansion.py`、完成记录 `../docs/g33/G33-完成记录.md`；G12/G26/G28/G31 报告原样保留。
- 复现：外部原始文件仅缓存在本地 gitignored `eval/cache/g33_external/`（Latvian `Plate_waste_december_2023.xlsx` + `Read_me.txt`、SummEval `model_annotations.aligned.jsonl`）；执行 `.\.venv\Scripts\python.exe -m shiheng.evaluation.g33_public_proxy_expansion run --out-dir eval/reports/g33` 即可重建摘要与 manifest（不调用外部 API、不访问网络）；本地重新 prepare Latvian/G12 参考 JSON 分别需 openpyxl/原始缓存文件。代码/测试/数据/证据提交 `4c92443`，README `4a29e9e`；CI run `50223819717` 四 job 全绿（backend / frontend / e2e-live / ui-e2e）。
- 口径边界：**G33 是 G31 之后的第二阶段公开临时代理扩充，不是真实验收结果**；Latvian 学校食堂称重不是中国企业食堂或食衡现场实验，企业食堂案例只有 2 家/6 个月公开聚合，FoodNExTDB EWR 缺口只作复核工作量代理而非 G26/G28 人工逐张修正率，SummEval 不是食衡 RAG 回答五维人工评分，OLIO 不是家庭计划分享链接事件；四类真实数据缺口仍为 `pending`，后期必须用真实企业历史消耗/成本台账与现场降本实验、G26/G28 人工逐张审核、G12 真实人工评分、真实家庭反馈/分享使用数据替换；不改写 G12/G26/G28/G31 原报告。

### G34：可选 Sentry 错误监控接入（后端 + 前端，默认关闭）

| 检查 | 实测 |
|---|---|
| 后端配置与初始化 | `Settings` 新增 `sentry_dsn=""`、`sentry_environment="development"`、`sentry_release=None`、`sentry_traces_sample_rate=0.0`（`SHIHENG_SENTRY_*`）；`src/shiheng/api/observability.py` 的 `init_sentry()` 无 DSN 直接返回 False 不调用 `sentry_sdk.init`，有 DSN 校验采样率 0–1 后初始化 `sentry-sdk 3.1.0`（`max_request_body_size="never"`、`traces_sample_rate`、`before_send`/`before_send_span`/`before_breadcrumb`）；`create_app` 在创建 FastAPI 前调用，生产默认关闭且旧行为不变 |
| 隐私与脱敏 | 使用 Sentry 3.1 `data_collection` 关闭用户信息/Cookies/URL query/body/stack variables/GenAI/MCP/DB/queues；对 `/shared/plans/<token>` 与 `/api/v1/shared/plans/<token>` 路径令牌及前端 path/span description 做 `[redacted]` 替换，再递归清洗事件/Breadcrumb/Span（先收集所有 token 防止堆栈 `pre_context` 等漏出）；`authorization`/`cookie`/`x-api-key`/`x-auth-token` 等敏感头与键脱敏；删除 `user`、`request.query_string`/`data`/`cookies`，URL 去 query/fragment |
| 前端初始化与错误边界 | `@sentry/react 11.28.0`：`web/src/observability.ts` 的 `initFrontendObservability()` 仅 `VITE_SENTRY_DSN` 非空时 `Sentry.init`（`tracesSampleRate: 0`、`dataCollection` 关闭用户/Cookies/头/体/query/GenAI/MCP/DB/queues/栈变量，`beforeSend`/`beforeBreadcrumb` 脱敏）；`web/src/main.tsx` 渲染前初始化并用 `ErrorBoundary` 包裹 `<QueryClientProvider>`/`<App/>`；`ErrorBoundary.tsx` 捕获渲染错误经 `captureFrontendException` 上报并展示 `role="alert"` 可刷新 fallback；`web/src/vite-env.d.ts` 声明 `VITE_SENTRY_*` |
| 部署配置 | `docker-compose.yml` 给 `api` 增加 4 个 `SHIHENG_SENTRY_*` 环境变量（默认空/development/空/0.0），`web` 改为 `build.context/args` 透传 `VITE_SENTRY_*`；`web/Dockerfile` 构建前声明同名 `ARG`/`ENV`；`docker compose config --quiet` 通过，CI run 50231161790 的 e2e-live 已实际构建 api/web 镜像并验证环境变量/build args 透传（本地未重建容器） |
| 测试 | G34 相关 **11 passed**：后端单测 8（配置读取/默认关闭不调 init/隐私选项与回调绑定/非法采样率拒绝/event/breadcrumb/span 脱敏）+ API 3（`create_app` 无 DSN 不初始化、真实 FastAPI 未处理异常捕获与脱敏含堆栈源码 token、Sentry client 清理）；前端 `observability.test.ts` 5 + `ErrorBoundary.test.tsx` 2（无 DSN 不初始化/启用参数/event 与 breadcrumb 脱敏/`captureFrontendException`/错误边界 fallback 与正常渲染） |
| 门禁 | 默认后端 **308 passed / 12 deselected**（G33 297 + G34 11）；e2e-faults **4 passed**；ruff `All checks passed`；mypy **131** source files 0 错；前端 **14 files / 47 tests passed** + `npm run build` 成功（254 modules，JS 464.26 kB / gzip 145.36 kB） |

- 证据：`src/shiheng/api/observability.py`、`src/shiheng/api/config.py`、`src/shiheng/api/main.py`、`tests/unit/test_g34_observability.py`、`tests/api/test_g34_sentry_api.py`、`web/src/observability.ts`、`web/src/observability.test.ts`、`web/src/components/ErrorBoundary.tsx`、`web/src/components/ErrorBoundary.test.tsx`、`web/package.json`/`package-lock.json`、`docker-compose.yml`、`web/Dockerfile`、完成记录 `../docs/g34/G34-完成记录.md`。
- 口径边界：**G34 仅离线验证**（后端 TestClient + `_NoopTransport`，前端 Vitest mock），未配置真实 Sentry DSN、未验证真实线上 ingestion/告警/Source Map 上传/Release 自动化；默认关闭不改变既有无 DSN 行为；脱敏覆盖路径分享令牌、敏感头/键与 URL query/fragment，但不等同于完整安全审计；`docker compose config --quiet` 仅校验语法，未在本机重建 api/web 镜像。

### G35：多食堂、多地区配置支持（P1 / 合成配置能力）

| 检查 | 实测 |
|---|---|
| 食堂与区域配置 | `data/canteen/region_prices.json` 定义 3 条合成区域价格策略（CN 1.00 全国基准、CN-SH 1.08 华东示例区、CN-GD 0.95 华南示例区，均 `synthetic=true`、`data_version=canteen-region-fixture-2026.12`）；`data/canteen/canteens.json` 新增 `canteen-500-east`（500 人、CN-SH、28 天三餐预算 5.50/8.00/6.00、总预算 280000）与 `canteen-320-south`（320 人、CN-GD、4.80/6.80/5.30、总预算 150000），共享菜品/菜谱/标准/产能/供应商 fixture；默认 `canteen.json` 不改，`load_canteen_catalog()` 继续返回默认食堂且 facts/成本逐项不变（价格指数为 1 时跳过乘法） |
| 目录加载与校验 | `canteen.models.RegionPricePolicy`（region/label/price_index 0<index≤10/synthetic/data_version）+ `CanteenCatalog.region_label`；`load_canteen_catalogs()` 默认食堂永远第一、`canteens.json` 可选追加，校验重复 canteen id、重复 region、未知 region；`region_prices.json`/`canteens.json` 缺失时旧单食堂目录仍可加载（CN=1.00 默认策略）；非 1 指数对 25 个价格按 4 位小数 `ROUND_HALF_UP` 换算，不修改膳食营养与包装克重 |
| 后端多食堂路由 | `ApiState` 持有 `canteen_catalogs`/`canteen_services`/`canteen_exports` 映射并共享同一 `SqlAlchemyCanteenReportRepository`；`CanteenReportService.get` 仅返回本食堂报告；`CanteenTaskManager` 兼容既有单 service 构造并新增 `services=` 映射，生成/重算/列表按食堂或报告归属路由；`GET /api/v1/canteens?region=` 返回全部/过滤食堂，`CanteenSummary`/`CanteenDetail` 加性返回 `region`/`region_label`/`currency`，详情/历史/报告详情/基线对比/PDF/发布/克隆/重算按报告归属食堂解析，未知食堂统一 404 |
| 前端食堂/地区选择器 | `web/src/types.ts` 的 `CanteenSummary` 加 `region`/`region_label`/`currency`；`CanteenReportPage` 请求 `GET /api/v1/canteens` 并渲染带区域标签的「选择食堂」下拉和地区 chip；切换食堂同步清空 `reportId`/`taskContext`/`notice`/`actionError`/`section`，任务/通知/动作错误均带 `canteenId` 并在成功/失败回调校验当前上下文，查询失效按变量所属食堂执行；旧食堂迟到任务结果不污染当前视图；基线对比 caveat 改为使用 `report.canteen_id` |
| 测试 | G35 新增后端 **7** 个（目录单测 5：3 个合成 profile/默认 facts 与 legacy 输出不变、区域指数价格与成本方向且营养不变、未知 region 拒绝、重复 id 拒绝、缺失可选文件兼容；API 2：列表排序/region 过滤/详情/未知 404、`canteen-320-south` 生成→历史隔离→基线对比→PDF→发布锁定→锁定重算 422→克隆 v2）；前端新增 1 个 `CanteenReportPage` 用例（切换食堂、清空旧报告/任务、迟到旧任务不劫持、新食堂 POST 与报告载入） |
| 门禁 | 默认后端 **315 passed / 12 deselected**（G34 308 + G35 7）；e2e-faults **4 passed**；ruff `All checks passed`；mypy **131** source files 0 错；前端 **14 files / 48 tests passed** + `npm run build` 成功（254 modules，JS 466.27 kB / gzip 145.89 kB）；`docker compose config --quiet` 通过 |

- 证据：`data/canteen/{region_prices.json,canteens.json}`、`src/shiheng/canteen/{models.py,catalog.py}`、`src/shiheng/api/{deps.py,main.py,routers/canteen.py}`、`src/shiheng/application/canteen_report_service.py`、`tests/unit/test_g35_multi_canteen.py`、`tests/api/test_g35_multi_canteen_api.py`、`web/src/components/{CanteenReportPage.tsx,CanteenReportPage.test.tsx}`、`web/src/{types.ts,styles.css}`、完成记录 `../docs/g35/G35-完成记录.md`。
- 口径边界：**区域价格系数与两个新增食堂均为合成 fixture**（`synthetic=true`），用于验证多食堂/多地区配置、路由隔离与前端切换，不是真实多地区市场价格、真实企业食堂台账或现场降本结果；真实企业历史消耗/成本与现场降本、G26/G28 人工逐张审核、G12 真实人工评分与真实家庭反馈/分享使用仍保持 `pending` 且未被本轮补写；本轮未新增迁移（复用既有 `canteen_reports` 表），未做 Postgres 活栈重建（CI e2e-live/ui-e2e 验证 Compose 活栈）。

### 质量门禁

- 测试：**350 passed**（默认套件，12 个 e2e 默认取消选择；G38 新增 13 个：接受状态/来源与证据摘要边界校验、与 G31/G33/G36/G37 历史来源一致、历史报告 pending 快照与指纹不变、确定性 manifest、8 类篡改/无来源拒绝；G37 新增 11 个：来源/四类缺口 pending 与 g37 归属、CrowdRAG-25 原始聚合指标、DFood-TJ/FoodBD 元数据与修正率 null、未决缺口 Shiheng 字段 null、确定性报告/上游指纹不变、7 类篡改拒绝；G36 新增 11 个：公开聚合代理来源/四类缺口边界、31 项派生算术、三项 CI 跨 0 不写降本、HelpSteer2 κ 聚合、Foodsharing.de 派生、CLI 与 5 类篡改拒绝；G35 新增 7 个：多食堂目录 5 + API/路由/导出 2；G34 新增 11 个：配置读取/默认关闭不初始化/隐私选项与 Sentry 3.1 `data_collection`/非法采样率拒绝、event/breadcrumb/span 脱敏、API 未处理异常捕获与堆栈 token 清洗、前端无 DSN 不初始化/启用参数/event/breadcrumb 脱敏/`captureFrontendException`/ErrorBoundary fallback；G33 新增 12 个：来源/5 个参考包与临时边界校验、Latvian 小 fixture 计算与差异/fail-closed、SummEval 小 fixture 均值/分布/pairwise 一致率与非法输入拒绝、FoodNExTDB EWR 缺口/OLIO 派生与 average 校验、prepare-human-review/household 参考一致、report/manifest 写出且上游指纹与文件哈希不变、CLI run 入口、4 个 loader 拒绝非 pending、来源 loader 拒绝非 pending 缺口；G32 新增 12 个：对象存储适配器 5 + API 7（存原图读回/安全头/跨家庭、disabled 旧行为、put 失败无副作用、视觉失败清理、重启+篡改+缺对象、discard 清理、未知 backend）；G31 新增 5 个：参考包/临时边界校验、派生公式与异常输入 fail-closed、拒绝真实 claim/原报告 pending 校验、run 写出 summary/manifest 且原报告哈希未变、prepare-jfb 双编码 ingredient_names；G30 新增 5 个：清单/registry/派生代理校验、FPB 拒绝非正克重、MT-Bench 多数/平票/expert/raw 规则、Food Waste 汇总规则、FPB 真实接口契约与代理边界/证据哈希；G29 新增 2 个：外部清单/registry 校验 + 称重 MAPE/覆盖率/pork_loin 独立补充评测；G28 新增 7 个：首对象提取/截断闭合/严格 schema 拒绝、部分未知过滤与 AI run 记录、全未知拒绝无副作用、旧 payload 默认空列表、API 过滤未知并返回持久化提示、G28 评测模块鲁棒性/结果确定性（5+1+1）；G26 新增 9 个：G26 真实照片评测清单合同/指标与四类失败/无克重 MAPE 不伪造/重复合并/输出确定性/哈希与未知食材 fail closed/人工审核状态机；G25 新增 30 个：视觉合同/服务单测 11 + 适配器 8 + API 10 + 迁移 0011 1；前端新增 `InventoryPhotoPanel.test.tsx` 7 个，全前端 7 files / 29 tests passed；G9 新增 27 个：单测 8 + 集成 15 + API 4；G10 新增 15 个：单测 5 + 集成 6 + API 4；G11 后端零改动；G12 新增 16 个：检索消融 1 + RAG 无引用校验 1 + JudgeService 3 + 校准 7 + AI 模拟评分 4；2026-12-16 P1 医疗邻域收紧新增 8 个：`test_rag.py` 7 + `test_rag_api.py` 1；G13 新增 3 个：`test_g13_stability.py`；G12 补充 AI 助手代理校准新增 3 个：`test_g12_calibration.py` 现 10 个；G14 新增 11 个：偏好契约 4 + 偏好集成 3 + 偏好 API 3 + 迁移 0006 1；G15 新增 8 个：共享契约 2 + 共享集成 3 + 共享 API 2 + 迁移 0007 1；G16 新增 10 个：MCP 契约 3 + MCP 集成/协议 6 + 迁移 0008 1；G17 新增 8 个：PDF 单测 3 + PDF 集成 3 + PDF API 2；G18 新增 7 个：食堂 PDF 单测 3 + 集成 2 + API 2；G19 新增 23 个：重算单测 16（含 13 条坏请求参数化）+ 集成 4 + 迁移 0009 1 + API 2；G20 新增 10 个：发布契约/PDF 单测 3 + 服务/任务/克隆/拒绝集成 4 + 迁移 0010 1 + API 2；G22 新增 7 个：规则基线与对比单测 5 + cost/feasible/对比 API 2；G23 后端零改动：前端新增 3 个 `CanteenReportPage` 用例，前端 6 个测试文件 / 22 个用例通过（G11 新增 `RagAskPage.test.tsx` 4 个 + `IntakePage.test.tsx` 3 个；G12/G13/G14/G15/G16/G17/G18/G19/G20 前端零改动；G21 扩展 `CanteenReportPage.test.tsx` 至 5 个用例，新增 4 个：PDF 下载+发布锁定、锁定克隆+本地校验+重算任务切换、跨报告任务不劫持、发布 422 失败保留备注重试；G23 扩展至 8 个用例，新增 3 个：成本目标生成+基线对比面板、feasible 警告+对比 422 重试恢复、跨报告对比响应迟到隔离；G24 新增 6 个：公开参考登记校验、价格归一化与 16 食材对比、菜单/成本/预算/克重、fixture 与来源不变、CLI 确定性与 manifest、未知食材拒绝；G26 新增 9 个见 `tests/unit/test_g26_vision_eval.py`；G27 为纯前端：新增 5 个测试文件共 10 个用例（`share.test.ts` 2、`PreferencePanel.test.tsx` 3、`ShareExportPanel.test.tsx` 2、`SharedPlanPage.test.tsx` 2、`App.test.tsx` 1），全前端 **12 files / 40 tests passed**（G28 新增 `InventoryPhotoPanel` 未知食材提示 1 个））。
- 浏览器级 UI E2E：Playwright 10 个用例（3 spec；`cd web; $env:PLAYWRIGHT_CHANNEL="msedge"; npm run test:ui`，真实浏览器 + 活栈；覆盖家庭计划板/采购清单/AI 评审·解释·改进·运行轨迹闭环、G27 家庭页口味反馈/清空、owner PDF 下载、只读分享链接创建/撤销与独立公开只读页/公开 PDF、食堂 28 天报告与 G21 PDF 下载/发布锁定/克隆/重算全流程、G23 成本目标生成与基线对比面板、指南问答与智能录入/窄屏四页签；G11 新增 `e2e/rag-intake.spec.ts` 3 个，并适配 CI 无 Ollama 的规则兜底分支；本地活栈 Ollama 路径完整走过澄清 → 草稿 → 落库派生家庭，验证后已清理测试生成的 `hx-*` 家庭；G21 本地 Edge + 临时 SQLite 后端 + Vite 活栈跑通 `canteen.spec.ts` 3 passed，G23 本地同构活栈跑通 `canteen.spec.ts` 4 passed，G27 本地 Edge + 临时 SQLite 后端 + Vite 活栈全量 **10 passed / 3 spec**（含新增 G27 用例与既有家庭/食堂/AI 流程回归），全量 10 个由 CI ui-e2e 执行）。
- Ruff：all checks passed。
- mypy：134 source files，no issues。
- 前端构建：`npm run build` 成功（G35 全量 14 files / 48 tests passed，254 modules，JS 466.27 kB / gzip 145.89 kB）。
- 一键部署：`docker compose up -d --build` → db(`pgvector/pgvector:pg16`)/api/web 三容器 healthy（G32 新增 `minio` 服务后共 db/api/minio/web 四容器；CI run 50217764809 已完成四容器 Compose 活栈启动与 E2E），此前 G10 活栈验证容器内 alembic 已到 `0005`（`guideline_chunks` 表 + vector 扩展 1.0.0，`ai_runs.plan_id` 可空 + `custom_households` + `guideline_chunks`）；G14 新增迁移 `0006`、G15 新增迁移 `0007`、G16 新增迁移 `0008`、G19 新增迁移 `0009`、G20 新增迁移 `0010`、G25 新增迁移 `0011` 均已在真实 Alembic 测试（SQLite）验证 upgrade/downgrade，尚未重建 Postgres 活栈验证 0006–0011；G17/G18 PDF 导出为纯只读无新迁移，G19 引入 `0009_canteen_report_versions`、G20 引入 `0010_canteen_report_publication`、G25 引入 `0011_inventory_photos`（最新迁移 `0011`）；`GET http://localhost:5174/healthz` → 200。活栈已冒烟：`POST /api/v1/intake/understand`（正常 200 / 注入 400）、`understand → commit`（派生家庭创建成功）、`POST /api/v1/rag/ask`（食盐题 200 answered + 引用、猪肉价格题 200 refused + `gap`、注入 400）；`guideline_chunks` 39 行且 `embedding_model=bge-m3`。
- CI：`.github/workflows/ci.yml`（backend / frontend / e2e-live / ui-e2e）；本地同构脚本 `pwsh scripts/ci.ps1 -WithE2E` 输出 `CI OK`；GitHub 远端 `https://github.com/lps2004/shiheng`，Actions run 49718738880 四 job 全绿（backend 1m34s / frontend 17s / e2e-live 1m55s / ui-e2e 2m14s；runner 无 Ollama 时 AI 走模板兜底）；G9 推送后 run 49728630984 四 job 全绿（frontend 18s / backend 1m37s / e2e-live 1m52s / ui-e2e 1m34s）；G10 推送后 run 49739356938 四 job 全绿（backend 1m38s / frontend 27s / e2e-live 1m45s / ui-e2e 2m07s）；G11 推送后 run 49745860265 四 job 全绿（backend 1m26s / frontend 25s / e2e-live 1m36s / ui-e2e 1m59s；`ui-e2e` 无 Ollama 走兜底分支通过）；G12 推送后 run 49755529909 四 job 全绿（frontend 15s / backend 1m18s / e2e-live 2m0s / ui-e2e 1m55s）；AI 模拟评分占位推送后 run 49759155762 四 job 全绿（backend 1m38s / frontend 17s / ui-e2e 1m47s / e2e-live 1m58s）；医疗邻域收紧与重跑推送后 run 49768248351 四 job 全绿（backend 1m34s / frontend 22s / e2e-live 1m55s / ui-e2e 1m36s）；G13 推送后 run 49772352857 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G14 推送后 run 49783436909 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G15 推送后 run 49788649932 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G16 推送后 run 49793934878 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G17 推送后 run 49797895256 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G18 推送后 run 49802635032 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G19 推送后 run 49809674144 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G20 代码/证据推送后 run 49815817684 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G22 代码/证据推送后 run 49971856123 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G23 代码/测试/样式推送后 run 49989414969 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G24 代码/测试/数据/证据推送后 run 49995056631 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G24 caveat 文字修正推送后 run 49996580878 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G25 代码与 README 推送后 run 50011469994 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G25 测试稳定性修复提交 `96f7627` 推送后 run 50013473945 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G26 真实照片评测试点提交 `74dcb36` + README `466e40b` 推送后 run 50041677257 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G26 50 张扩充提交 `93614b3` + README `1496632` 推送后 run 50047837558 四 job 全绿（backend / frontend / e2e-live / ui-e2e）。G26 100 张扩充提交 `b9aa30f` 推送后 run 50059723595 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G27 前端提交 `731a843` 推送后 run 50066461851 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G28 代码/证据 `8252dc3` + README `cf71721` 推送后 run 50073725818 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G29 代码/证据/评测 `f20c5eb` + README `73243cc` 推送后 run 50085789210 四 job 全绿（backend 2m50s / frontend 23s / e2e-live 2m4s / ui-e2e 2m18s）。；G30 代码/证据/评测 `dd00e78` 推送后 run 50204765682 四 job 全绿（backend 2m19s / frontend 18s / e2e-live 2m13s / ui-e2e 2m18s）；G31 代码/证据/评测 `4f45d46` + README `90d0855` 推送后 run 50211555499 四 job 全绿（backend 2m36s / frontend 23s / e2e-live 2m11s / ui-e2e 2m3s）；G32 代码 `9a26241` + README `31eeb38` 推送后 run 50216874254 的 `e2e-live`/`ui-e2e` 因官方 `minio/minio` 镜像下架在 Compose 启动失败，提交 `01e444c` 改用固定 digest 的 `pgsty/minio` 社区镜像后 run 50217764809 四 job 全绿（backend / frontend / e2e-live / ui-e2e，真实四容器 Compose 活栈）；G33 代码/测试/数据/证据 `4c92443` + README `4a29e9e` 推送后 run 50223819717 四 job 全绿（backend / frontend / e2e-live / ui-e2e）；G34 代码 `76b8b19` + README `799da01` 推送后 run 50231161790 四 job 全绿（backend / frontend / e2e-live / ui-e2e，其中 e2e-live 实际构建 api/web 镜像并验证 G34 环境变量/build args）；G35 代码 `c4c9141` 推送后 run 50240753210 四 job 全绿（backend / frontend / e2e-live / ui-e2e，真实 Compose 活栈回归）；G37 代码/证据 `166c14d` 推送后 run 50251484136 四 job 全绿、README `cc25362` 推送后 run 50252877215 四 job 全绿；G38 代码/数据/测试/报告 `b7ebc8e` 推送后 run 50256244176 四 job 全绿（frontend 20s / backend 3m4s / e2e-live 2m6s / ui-e2e 2m17s）。
- E2E 偏差：E2E-02（NL 抽取→澄清→计划）已在 G9 由 API 闭环测试（`tests/api/test_intake_api.py`）覆盖；E2E-10（RAG 拒答）已在 G10 由 `tests/api/test_rag_api.py`（证据不足拒答、注入 400）+ 活栈冒烟覆盖，P0 曾用等价拒收场景替代，详见 `../docs/g8/G8-完成记录.md` §4.1 与 `../docs/g10/G10-完成记录.md`。

> G4 是 21 个计划 ×3 的 AI 链路评测，不是 200 家庭全量评测；G4 已在 G6 精度改动后重跑（2026-12-16），数字与当前代码一致。简历数字必须注明模型（qwen2.5:7b 本地）、缓存路径与重跑日期。

## 4. 目录

```text
shiheng/
  src/shiheng/
    shared/        # ID、错误、单位、金额
    catalog/       # 食物/菜谱/价格/家庭模型 + fixture 加载
    nutrition/     # 营养计算 + 每人目标 + 份量系数
    planning/      # 候选过滤 + CP-SAT + 采购 + 版本 diff
    verifier/      # 独立校验 + 20 个种子错误 + grocery 校验
    application/   # 用例层 + PlanRepository 端口
    infrastructure/# SQLAlchemy 模型/DB/仓库适配器（含 G25 `inventory_lots`/草稿仓储；G32 `object_storage.py` MinioObjectStorage 对象存储适配器）
    api/           # FastAPI 组合根/路由/错误映射（含 /api/v1/rag/ask、/api/v1/households/{id}/inventory-photos；G32 原图读取端点与 STORAGE_UNAVAILABLE 503 映射；G34 observability.py 可选 Sentry 初始化与脱敏）
    canteen/       # G7 食堂目录、CP-SAT 28 天求解器、独立校验器、报告构建；G19 adjustments.py 调整契约/快照与换菜约束；G20 release.py 发布锁定请求契约；G22 baseline.py 规则基线 + comparison.py 对比/价格敏感性
    ai/            # 契约/端口/Ollama/Fake/prompts/PlanInsightService + G9 intake/guardrails + G10 embeddings/retrieval/rag/citations + G12 judge + G14 preference + G16 tools (FastMCP) + G25 vision_contracts/vision（库存拍照草稿与确认、VisionClient 适配器）
    application/   # PlanningService + G14 preference service + G15 share_service/share_contracts + G17 plan_export/plan_pdf + G18 canteen_report_export/canteen_report_pdf/pdf_layout + G19 canteen_report_service 重算/版本链/任务重试 + G20 发布锁定/克隆 + G22 成本目标/基线对比 + export_contracts (+ G16 tools 在 ai/tools)
    evaluation/    # G1/G2 smoke、G4/G6/G7/G9/G10/G12/G13/G14/G15/G16/G17/G18/G19/G20/G22/G24/G26/G28/G29/G30/G31/G33 评测（g12_ablation/g12_judge/g12_calibrate/g12_simulate_raters/g13_stability/g14_preference_eval/g15_share_eval/g16_mcp_eval/g17_pdf_eval/g18_canteen_pdf_eval/g19_canteen_recalc_eval/g20_canteen_release_eval/g22_canteen_baseline_eval/g24_public_reference_eval/g26_vision_eval/g28_vision_eval/g29_external_supplement_eval/g30_external_proxy_eval/g31_public_proxy_pack/g33_public_proxy_expansion）
  alembic/         # 0001 plans、0002 ai_runs、0003 canteen_reports、0004 custom_households、0005 guideline_chunks、0006 preference_memory、0007 plan_share_links、0008 mcp_tool_calls、0009 canteen_report_versions、0010 canteen_report_publication、0011 inventory_photos 迁移
  data/fixtures/   # 25 食物/22 菜谱/3 家庭/25 价格 + manifest
  data/canteen/    # G7 默认食堂 800 人 fixture（60 菜品/27 标准/产能/25 供应商）+ G35 canteens.json 两个合成食堂与 region_prices.json 合成区域系数
  data/guidelines/ # G10 指南原创摘要知识卡 39 条（非原文转载）
  data/reference/  # G24 公开资料来源登记表（g24_public_sources.json；8 来源/观测，仅外部量级参考）+ G26 真实照片评测清单（g26_vision_eval_set.json；100 张 Pexels 来源/作者/许可/sha256/期望食材，含 1 张页面显示 CC0）+ G29 外部补充（g29_external_sources.json 数据集/公共食堂登记、g29_nutrition5k_weighed_subset.json 20 张称重子集、g29_pork_loin_public_images.json 2 张 Wikimedia 生猪肉里脊图）+ G30 外部代理（g30_external_proxy_sources.json 3 数据集与 4 个不可替代项、g30_fpb_weighed_subset.json 9 张 FPB 称重子集、g30_mt_bench_proxy.json MT-Bench 人类一致性代理、g30_food_waste_baseline.json Food Waste 16 receipt 结构化基线）+ G31 临时代理（g31_public_proxy_sources.json 5 在用/3 考虑未用来源与 4 类缺口状态、g31_canteen_history_cost_proxy.json 意大利单企业食堂公开聚合与示意算术、g31_human_review_proxy.json JFB 1,000 张人工校验标注摘要、g31_g12_human_rating_proxy.json RAGTruth + HealthCLBench 代理锚点、g31_household_feedback_proxy.json Food.com 698,901 条交互派生统计）+ G33 扩大临时代理（g33_public_proxy_sources.json 5 新增在用/4 考虑未用来源与 4 类缺口状态、g33_canteen_field_proxy.json Latvian 4 校 5,751 餐称重微数据 + Orr & Goossens 2024 企业食堂公开聚合、g33_human_review_proxy.json FoodNExTDB EWR 基准、g33_g12_human_rating_proxy.json SummEval 51,200 个 1–5 维人工评分、g33_household_sharing_proxy.json OLIO 食物分享平台聚合）+ G36 公开聚合补充（g36_public_proxy_sources.json 5 在用/3 考虑未用与四类缺口状态、g36_canteen_field_proxy.json Google 企业餐饮 + UK 工作场所 RCT 聚合、g36_human_review_proxy.json MyFoodRepo-273、g36_g12_human_rating_proxy.json HelpSteer2、g36_household_sharing_proxy.json Foodsharing.de）+ G37 公开原始/可验证餐食代理补强（g37_public_raw_proxy_sources.json 3 在用/4 考虑未用与四类缺口状态、g37_g12_crowdrag_proxy.json CrowdRAG-25 原始逐条人工判定聚合、g37_human_verified_meal_proxy.json DFood-TJ + FoodBD 元数据）+ G38 公开真实数据验收（g38_public_real_data_acceptance.json 四类 P1 缺口接受状态、18 个公开真实数据集、非阻塞残差字段与证据引用指纹）
  tests/           # 350 个默认后端测试 + 12 个 E2E（tests/e2e，-m e2e 才运行；G38 新增 test_g38_public_data_acceptance.py 13；G37 新增 test_g37_public_raw_proxy.py 11；G36 新增 test_g36_public_proxy_followup.py 11；G35 新增 test_g35_multi_canteen.py 5 + test_g35_multi_canteen_api.py 2；G34 新增 test_g34_observability.py 8 + test_g34_sentry_api.py 3；G33 新增 test_g33_public_proxy_expansion.py 12；G32 新增 test_object_storage.py 5 + test_inventory_photo_object_storage.py 7）
  scripts/         # G8 本地 CI 门禁脚本 ci.ps1
  .github/         # G8 GitHub Actions 工作流（backend / frontend / e2e-live / ui-e2e）
  web/             # React 19 + TS + Vite 前端（含 G11 指南问答页 / 智能录入页、G21 食堂报告 PDF/发布锁定/克隆/重算/打印 CSS、G23 成本目标生成/基线对比面板、G25 家庭页库存拍照确认面板、G27 家庭页口味反馈/偏好管理与计划 PDF/只读分享面板、独立公开只读分享页 `/shared/plans/:token`、G34 observability.ts/ErrorBoundary.tsx 可选 Sentry 与渲染错误边界、G35 食堂/地区选择器与切换上下文隔离）、Vitest（14 files / 48 tests）、Playwright（3 spec / 10 tests）、Nginx Dockerfile
  eval/reports/    # G1/G2/G4/G6/G7/G9/G10/G12/G13/G14/G15/G16/G17/G18/G19/G20/G22/G24/G26/G28/G29 CSV/JSON（G12 含消融与 Judge 报告，G14 含偏好场景，G15 含共享链接安全探针，G16 含 MCP 协议/审计探针，G17/G18 含 PDF 导出探针，G19 含食堂重算版本链探针，G20 含发布/锁定/克隆探针，G22 含规则基线/成本目标/敏感性探针，G24 含公开参考校准 summary/CSV/manifest，G26 含 100 张真实照片 summary/predictions/human_review_template/manifest（100 行待审模板），G28 含同一 100 张真实照片的鲁棒性独立快照 summary/predictions/manifest 且不改写 G26，G29 含 Nutrition5k 20 张称重子集与 2 张 pork_loin 补充的 summary/predictions/manifest；G30 含 FPB 9 张称重子集 + MT-Bench + Food Waste 派生代理的 summary/predictions/manifest；G31 含四类真实数据缺口临时代理的 summary/manifest（不改写 G12/G26/G28/G29/G30 原报告）；G32 为对象存储基础设施接入，无新增 eval 归档（证据为 test_object_storage.py 5 + test_inventory_photo_object_storage.py 7 + 本地 MinIO 兼容服务端真实读写验证）；G33 含四类真实数据缺口扩大临时代理的 summary/manifest（记录 G12/G26/G28/G31 上游报告指纹，不改写原报告）；G36 含第三轮公开聚合代理 summary/manifest；G37 含第四轮公开原始/可验证餐食代理 summary/manifest（记录 G12/G26/G28/G31/G33/G36 上游报告指纹，不改写原报告）；G38 含公开真实数据验收层 summary/manifest（4/4 缺口 accepted、18 个公开真实数据集、历史 G31/G33/G36/G37 pending 快照与指纹保持不变、确定性 manifest）；G23/G25 前端 UI 证据为测试/活栈输出，无新增归档）
```

## 5. 关键约束

- CP-SAT 是硬约束的唯一裁决者；LLM 只提议/解释，不产营养数字。
- 计划必须通过独立 `verifier` 才能返回；LLM 的改进提议也必须走 `replan` 并通过 Verifier。
- G1：菜谱所需食材必须已在库存中；G2：允许按包装采购，但采购量必须是整数包。
- G2 预算用周预算 ×1.03；G1 预算用日预算。
- 份量用“家庭份量单位 = 成员份量系数之和”；每个成员按自己的系数取营养。
- 过敏原按食材展开；未知状态不放行。
- `waste_g` 只算包装取整 surplus，不把周结束后仍可食用的库存算成浪费。

- G10 RAG 的 LLM 输出不直接可信：回答必须经确定性引用校验（引用 id 命中集合、数字原文可证、bigram 覆盖阈值），不通过则剔除/拒答；证据不足必须拒答并给出 `gap`。
- 指南知识卡为原创摘要（非原文转载），`source_url` 仅指向机构官网入口；检索索引保存 `embedding_model`，模型切换时按 model+ids 重建。

## 6. 当前明确不做

- 批次级“先到期先用”；目前 FEFO 是对计划总用量做批次分配，不是按天排程。
- 单 worker 严格多样性求解的稳定性；h3 低库存 5s 单 worker 可能 UNKNOWN，需降级/调参。
- 正式 AI 评测集/P95/token 成本已完成 G4-2（21 计划 ×3）；200 家庭全量尚未开始。
- RAG 的交叉编码器 reranker（BGE-reranker）未引入；G12 已完成 5 配置消融与 Judge 五维评分工具链，但 **Judge-人工相关性 ≥0.70 因尚无真实人工评分仍为未验证**（`awaiting_human_ratings`）；AI 模拟评分占位（`simulated_ai_ratings`，overall Spearman 0.6128）仅用于验证校准工具链，不是人工校准。
- 偏好学习：G14 已完成后端显式偏好记忆（`preference_profiles` + `feedback_events` + 软目标），G27 已补家庭页显式反馈/偏好档案/清空前端入口与只读分享/PDF 下载 UI，**尚未做真实家庭反馈语料评测或真实用户偏好学习效果验证**；家庭共享只读链接后端 G15、家庭计划 PDF 导出（owner + 共享令牌）G17、食堂报告 PDF 导出 G18、食堂报告前端 PDF 下载/打印 CSS G21 与家庭页/公开分享页前端入口 G27 已完成，**未做公开分享访问统计/真实家庭共享使用验证**；G16 已完成本地 stdio MCP 5 工具与审计，未做远程 HTTP/SSE 鉴权限流、审计保留脱敏策略与真实 MCP 宿主集成；多轮对话式 RAG；真实人工评分与 Judge 校准（G12 待真实评分者填写 `human_ratings.csv`）。
- B 食堂 28 天只读报告（P0）已完成于 G7；G18 完成 PDF 导出（FR-C-13）；G19 完成参数调整/重算（FR-C-12：预算/标准/产能/换菜、版本链、迁移 0009）；G20 完成发布/锁定/克隆（FR-C-11：发布即锁定、锁定报告拒绝重算/重试、克隆未锁定新版本、迁移 0010）；G21 完成前端增强（PDF 下载/打印 CSS、发布锁定与备注、克隆新版本、预算+午餐工时重算、历史版本/锁定状态、任务上下文归属与失败重试）；G22 完成基线对比与价格敏感性（确定性 7 天循环规则基线、`objective=cost` 生成、只读公平对比 API、5 个价格冲击仅重算固定菜单）；G23 完成前端对比闭环（成本目标生成按钮、基线对比 tab、公平检查/敏感性/口径展示、错误重试与跨报告异步隔离）——均为合成 canteen-800 fixture 上相对规则基线的实验，**不是真实企业基线/人工菜单/现场降本实验**。发布锁定不可逆（无解锁接口）；重算/克隆不修改父报告，版本为 DAG 分支语义（非全局单调版本）；异步任务仍为进程内 ThreadPoolExecutor 非持久队列；未重建 Postgres 活栈验证 0009/0010；浏览器打印 CSS 未做实体打印/跨浏览器打印/PDF-A/无障碍验收。
- 库存拍照多模态：G25 已完成 FR-H-06 识别→待确认草稿→人工确认→入库/计划闭环（自动套件用脚本化 `FakeVisionClient` 证明协议、状态机、持久化、API 与 UI）；2026-12-17 已用本机既有 NVIDIA key 对一张 AI 生成测试图完成真实 API smoke（Nemotron 3 Nano Omni，真实 FastAPI analyze 201，4.45s，egg 100g@0.95、rice 500g@0.9）；G26 已补 100 张 Pexels 真实照片评测与真实 NVIDIA 单次评测证据（`eval/reports/g26`：ok 81/schema 15/unknown 4、micro P 0.8404 / R 0.6991 / F1 0.7633、macro 0.723、集合完全匹配 69/100=0.69、延迟 mean 4173.7ms / median 3725.0ms / P95 7038ms，覆盖 24/25 catalog 食材），达到 FR-E-11 的 50–100 张上限，但**仍不是企业现场准确率**：公开图无称重克重真值（MAPE `not_evaluated/null`）、无人工逐张审核（人工修正率 `pending/null`），本次 14 例 invalid JSON + 1 例 grams=0 校验失败与 4 例 unknown_food 整份拒绝是真实问题；G28 已对生产解析器增加首对象提取/仅补缺失闭合符修复与未知食材逐项过滤（草稿 `unknown_food_ids` + 前端提示，严格数值 schema 不变），独立 100 图真实快照 `eval/reports/g28` 为 ok 100/schema 0/unknown 0、忽略未知 7 例 21 项、micro P 0.7609/R 0.9292/F1 0.8367、macro 0.7964、精确匹配 79/100（单次采样、非纯解析收益、G26 报告不变）；G29 另建独立外部补充：Nutrition5k 20 张真实称重单食材子集实测 micro F1 0.9231、集合匹配 0.9，matched-only MAPE 184.07%（覆盖率 0.9，仅匹配项口径），2 张 Wikimedia `pork_loin` 公开图 1/2 正确、1/2 误判 salmon（无称重真值 MAPE null）；G30 另建独立公开 external proxy：FPB 9 张真实称重份量实测 ok 9/9、micro P 0.75/R 1.0/F1 0.8571、精确集合 6/9（3 个 FP 均为 broccoli 图误报 cabbage/菜花干扰）、matched-only MAPE 207.96% / MAE 168.678g（覆盖率 1.0，rice 三张均预测 500g），MT-Bench 人类多数投票 vs GPT-4 exact 68.43%（1,232 pair）仅作 LLM judge 一致性代理，Food Waste 16 receipt 退回率均值 29.30% 仅作剩餐量级参考（未跑视觉预测）；**真实企业食堂历史消耗/现场降本、G26/G28 人工逐张审核、G12 真实人工评分与真实家庭反馈仍无法由联网搜索解决（G26/G28 MAPE/人工修正率保持 null/pending）**；真实冰箱/企业现场准确率仍未知；G32 已接入 MinIO 对象存储用于库存拍照原图（Compose 启用，默认 `disabled` 不存原图；`discard` 删除为 best-effort；无账号鉴权仍按 `household_id` 资源作用域），本地评测图片缓存仍 gitignored 不入库；迁移 0011 仅 Alembic SQLite 验证，未重建 Postgres 活栈。G31 已为四类剩余 P1 真实数据缺口临时启用公开代理（意大利企业食堂公开聚合、JFB 人工校验标注、RAGTruth + HealthCLBench 人工标注/rubric、Food.com 用户-菜谱交互），但全部标 `temporary_proxy_in_use_until_*` 且 `real_data_status=pending`，**不是真实企业基线/现场降本、真实人工逐张审核、G12 真实人工评分或真实家庭/分享使用结果**；G12 `judge_calibration.json` 仍 `awaiting_human_ratings`，G26/G28 `summary.json` 的 MAPE 仍 `not_evaluated/null`、人工修正率仍 `pending/null`，后期仍需真实企业数据、真实人工与真实家庭数据替换；Wiley SI S2 原始 XLSX（HTTP 403）与 ScienceDB 拍照编码食物浪费数据集（限制获取）未取得，G31 不含原始每日台账。
- 错误监控：G34 已接入可选 Sentry 错误监控（后端 `sentry-sdk 3.1.0` + 前端 `@sentry/react 11.28.0`，默认关闭，仅配置 DSN 时初始化）；仅以 TestClient + `_NoopTransport` 与 Vitest mock 离线验证，未用真实 Sentry DSN 验证线上投递/告警/性能追踪，未上传 Source Map；脱敏为本地逻辑测试，不宣称完整 PII 合规认证。
- 认证/多租户。

## 7. 下一步

1. 扩展 200 家庭评测的覆盖率（例如扩菜谱池或分阶段求解/热启动），不靠放宽约束刷数字。
2. LLM Judge 人工校准（真实评分者填写 50 份 `human_ratings.csv` → `g12_calibrate`，按 Spearman 与 95% CI 判定是否 ≥0.70；当前已用 AI 模拟评分 `--ratings-kind simulated` 跑通工具链，但模拟结果不替代人工校准）；医疗邻域拒答已于 2026-12-16 收紧（`medical_scope_verdict`，G10 证据不足拒答 30/30）；G10 之后可评估引入交叉编码器 reranker。
3. 前端桌面 1280 截图验收与可访问性检查（G11 已完成 1440×900 / 390×844 抽查与 `:focus-visible` 样式；G27 已完成家庭页与公开分享页 1440/1280/390 `scrollWidth` 溢出 0 检查、Tab 焦点环抽查与公开页响应式截图，尚未做完整 WCAG/跨浏览器审计）。
4. 明确标记：G4/G6/G9/G10 数字必须注明口径；B 食堂只写报告生成/一致性，不写降本；G10 当前拒答 30/30=100%（其中 4 条医疗邻域为确定性范围检查拒答，须与 LLM 充分性拒答分开说明）；G12 消融与 Judge 为本机 `qwen2.5:7b` 单模型单次运行、小样本，不宣称单个组件大幅增益；无真实人工评分前不写 Judge-人工相关性 ≥0.70。
5. 保持确定性内核，LLM 不允许绕过 Verifier / 引用校验。
6. G16 MCP 工具服务已完成本地 stdio 5 工具与审计；远程 HTTP/SSE 鉴权/限流、审计保留脱敏策略与真实 MCP 宿主集成属于后续生产化边界。
7. G17 家庭计划 PDF（owner + 共享令牌）、G18 食堂报告 PDF（FR-C-13）、G19 食堂报告调整/重算（FR-C-12，预算/标准/产能/换菜、版本化、迁移 0009）、G20 食堂报告发布/锁定/克隆（FR-C-11，发布即锁定、克隆新版本、迁移 0010）、G21 食堂报告前端增强（PDF 下载/打印 CSS、发布锁定、克隆、预算+午餐工时重算）、G22 食堂基线对比/价格敏感性（FR-C-14 / FR-E-12，确定性规则基线 + `objective=cost` + 只读对比 API + 5 个价格冲击，合成 fixture 规则基线实验）、G23 食堂报告前端成本目标生成/基线对比面板、G24 公开资料校准/外部参考（8 个公开来源、16 食材量级检查、菜单/预算/克重口径并列，离线确定性评测 `eval/reports/g24`）、G25 库存拍照多模态确认闭环（FR-H-06，迁移 0011，脚本化 `FakeVisionClient`）、G26 FR-E-11 真实照片图片评测（由 13 张试点扩充至 100 张 Pexels 真实图 + NVIDIA 免费 API 单次评测，`eval/reports/g26`，达到 50–100 张上限；MAPE/人工修正率未评估）与 G27 家庭页显式口味反馈/偏好管理、owner 计划 PDF 下载、只读分享链接创建/撤销及独立公开只读页 `/shared/plans/:token`（纯前端，12 files / 39 tests、本地活栈 E2E 10/10）、G28 视觉输出解析鲁棒性与未知食材过滤（首对象提取/截断闭合修复、部分未知逐项过滤与草稿提示、全未知仍拒绝，独立 100 图真实快照 `eval/reports/g28`，后端默认 261 passed、前端 12 files / 40 tests）、G29 剩余 P1 外部真实数据联网补充（4 个公开称重数据集与 5 个公共食堂来源登记；Nutrition5k 20 张真实称重单食材子集：micro F1 0.9231、集合匹配 0.9、matched-only MAPE 184.07% 覆盖率 0.9；2 张 Wikimedia `pork_loin` 生里脊公开图：1/2 正确、1/2 误判 salmon；独立 `eval/reports/g29`，后端默认 263 passed）、G30 公开 external proxy 补充（FPB 9 张独立称重份量：ok 9/9、micro F1 0.8571、精确集合 6/9、matched-only MAPE 207.96%；MT-Bench 人类多数投票 vs GPT-4 exact 68.43%/非平局 87.05%；Food Waste 16 receipt 退回率均值 29.30%/范围 6.18–54.76%；独立 `eval/reports/g30`，后端默认 268 passed）、G31 四类剩余 P1 真实数据缺口的临时公开代理包（5 个在用/3 个考虑未用来源；食堂公开聚合示意成本减少 56.35 欧元/日、JFB 1,000 张人工校验标注、RAGTruth 2,700 条/HealthCLBench 1,103 案例 4,931 rubric、Food.com 698,901 条交互/4–5 星 94.72%；独立 `eval/reports/g31`，后端默认 273 passed）、G32 P1 MinIO 对象存储接入（库存拍照原图持久化、`image_object_key` 可选字段无新迁移、`GET .../inventory-photos/{draft_id}/image` 按家庭+校验和读取、put/vision 失败清理与 503 无副作用、`discard` 清理原图、Compose 新增 MinIO 服务与持久卷；默认后端 285 passed）、G33 P1 四类真实数据缺口扩大公开临时代理（Latvian 4 校称重微数据、Orr & Goossens 2024 企业食堂聚合、FoodNExTDB EWR、SummEval 人工评分、OLIO 食物分享聚合，`eval/reports/g33`，默认后端 297 passed）、G35 多食堂/多地区配置（合成区域价格系数与两个额外食堂 profile、API/任务/导出按食堂路由、前端食堂/地区选择器与异步上下文隔离，默认后端 315 passed、前端 14 files / 48 tests）、G36 第三轮公开聚合代理补充、G37 第四轮公开原始/可验证餐食代理补强（CrowdRAG-25 原始人工判定 + DFood-TJ/FoodBD 元数据）、G38 公开真实数据验收层（按用户明确口径接受联网获取的公开真实数据作为当前真实验收替代数据，四类 P1 缺口当前状态由 pending 更新为 `completed_using_public_real_data` / `public_real_data_accepted`，共 18 个唯一公开真实数据集；历史 G31/G33/G36/G37 报告保持当时 `pending` 快照不改写；`eval/reports/g38`，默认后端 350 passed）均已完成；G35 仅合成配置能力，不写真实多食堂经营数据或真实地区市场价；G38 仅接受 G31/G33/G36/G37 已登记的公开真实数据集，合成 fixture 不计入真实数据；Shiheng 自有台账/现场降本、G26/G28 模型输出人工修正率与称重 MAPE、G12 Shiheng 50 条回答 Spearman 与 ≥0.70 校准、Shiheng 分享/反馈事件等私有/特定残差字段保持未测并列为非阻塞项，不伪造数值，后续有真实数据时可再补。

## 8. 相关文档

- 需求：`../食衡-需求文档-v1.2.md`
- 设计：`../食衡-设计文档-v1.0.md`
- 评测：`../食衡-评测方案-v1.0.md`
- 启动包：`../食衡-项目启动包.md`
- G0：`../docs/g0/`
- G1 完成记录：`../docs/g1/G1-完成记录.md`
- G2 完成记录：`../docs/g2/G2-完成记录.md`
- G3 完成记录：`../docs/g3/G3-完成记录.md`
- G4 完成记录：`../docs/g4/G4-完成记录.md`
- G5 完成记录：`../docs/g5/G5-完成记录.md`
- G6 完成记录：`../docs/g6/G6-完成记录.md`
- G7 完成记录：`../docs/g7/G7-完成记录.md`
- G8 完成记录：`../docs/g8/G8-完成记录.md`
- G8 演示脚本：`../docs/g8/G8-演示脚本-15min.md`
- G8 证据映射：`../docs/g8/G8-proof-map.md`
- G9 完成记录：`../docs/g9/G9-完成记录.md`
- G10 完成记录：`../docs/g10/G10-完成记录.md`
- G11 完成记录：`../docs/g11/G11-完成记录.md`
- G12 完成记录：`../docs/g12/G12-完成记录.md`
- G13 完成记录：`../docs/g13/G13-完成记录.md`
- G14 完成记录：`../docs/g14/G14-完成记录.md`
- G15 完成记录：`../docs/g15/G15-完成记录.md`
- G16 完成记录：`../docs/g16/G16-完成记录.md`
- G17 完成记录：`../docs/g17/G17-完成记录.md`
- G18 完成记录：`../docs/g18/G18-完成记录.md`
- G19 完成记录：`../docs/g19/G19-完成记录.md`
- G20 完成记录：`../docs/g20/G20-完成记录.md`
- G21 完成记录：`../docs/g21/G21-完成记录.md`
- G22 完成记录：`../docs/g22/G22-完成记录.md`
- G23 完成记录：`../docs/g23/G23-完成记录.md`
- G24 完成记录：`../docs/g24/G24-完成记录.md`
- G25 完成记录：`../docs/g25/G25-完成记录.md`
- G26 完成记录：`../docs/g26/G26-完成记录.md`
- G27 完成记录：`../docs/g27/G27-完成记录.md`
- G28 完成记录：`../docs/g28/G28-完成记录.md`
- G29 完成记录：`../docs/g29/G29-完成记录.md`
- G30 完成记录：`../docs/g30/G30-完成记录.md`
- G31 完成记录：`../docs/g31/G31-完成记录.md`
- G32 完成记录：`../docs/g32/G32-完成记录.md`
- G33 完成记录：`../docs/g33/G33-完成记录.md`
- G34 完成记录：`../docs/g34/G34-完成记录.md`
- G35 完成记录：`../docs/g35/G35-完成记录.md`
- G36 完成记录：`../docs/g36/G36-完成记录.md`
- G37 完成记录：`../docs/g37/G37-完成记录.md`
- G38 完成记录：`../docs/g38/G38-完成记录.md`
- ADR：`../docs/adr/`