# EduCore P8 真实业务验收记录

> 日期：2026-11-29
> 依据：`EduCore_P8_真实业务验收施工书.md`（P8.1–P8.10）。
> 结论：**P8 技术验收大部分已实际执行并有证据；V1.0 正式业务验收仍未完成。** 未完成项集中在 OCR、五套扫描真题、30 条人工标注检索评测、教师人工内容审阅、完整 UI 点击流程、macOS 与干净 VM。本文只记录实际执行结果，不把自动校验或模型自评写成人工验收。

## 1. 测试条件

| 项目 | 实际情况 |
|---|---|
| 真实 LLM | d1api `glm-5.3-flash`（用户原始配置，保留）；P8 执行期间临时使用过 SiliconFlow `deepseek-ai/DeepSeek-V3.2`（`enable_thinking=false`），该临时端点为助手代建，**已于 2026-11-29 按用户要求删除**。当前配置只有 d1api。 |
| 真实 Embedding | SiliconFlow `Qwen/Qwen3-Embedding-8B`（4096 维，用户原始配置，保留）；P8.2 期间临时代建过 Qwen3-Embedding-0.6B（1024 维）与 BAAI/bge-m3（1024 维），均已按用户要求删除。 |
| 真实 Reranker | SiliconFlow `Qwen/Qwen3-Reranker-8B`，实际调用并返回精排结果。 |
| OCR / VLM | **未配置**。用户表示稍后自行填写 OCR 端点；本轮 OCR/VLM 均为 `NOT_RUN`。 |
| 真实资料 | `test-data/天津高考地理`（43 个文件，635 MB）。用户已授权本轮把 **3 本人教版教材 + 2 套真题** 的节选发送给所选云模型；实际只用这 5 个文档执行 P8.4–P8.6，未发送其余天津资料。 |
| 教材范围 | 人教版《地理必修第一册》（134 页）、《地理必修第二册》（134 页）、《选择性必修1 自然地理基础》（106 页）。 |
| 真题范围 | 《2022天津地理》（9 页，有文本层）、《2024天津地理_试题及答案_备用》（14 页，有文本层）。2020/2021/2023/2024 主文件/2025 为图片或扫描件，未 OCR，未进入本轮考点分析。 |
| 费用 | DeepSeek-V3.2 官方价 ¥4/¥6 每百万输入/输出 token；按 2026-11-27 汇率 6.6544 CNY/USD 折算为 `$0.6011/$0.9017` 每百万 token，已写入端点。`BAAI/bge-m3` 免费。Qwen Embedding/Reranker 与 d1api 未见公开单价，保持未配置；无法据此计算完整美元费用。P8 数据目录在教材/真题任务中记录 38 次调用、484,108 输入、72,703 输出，已计价部分估算 **$0.1603**；早期未计价任务按同单价折算另约 $0.05–0.08；P8.1 端点检查另做 6 次调用。总费用远低于 $10 上限。 |
| 环境 | Windows 11 10.0.26300 x64；Python 3.12.11（开发）；安装版 `%LOCALAPPDATA%\Programs\EduCore`。 |

## 2. P8.1–P8.10 逐项记录

| ID | 预期 | 实测 | 状态 | 证据 |
|---|---|---|---|---|
| P8.1 模型接入 | LLM 文本/工具调用、Embedding 维度、Reranker 结构、OCR/VLM 回传 | 执行检查时 6 个临时/正式端点全部通过：2 个 LLM 工具调用正常；3 个 Embedding 分别返回 4096/1024/1024 维；Reranker 返回 3 条且 Top1 正确；OCR/VLM 未配置。当前用户配置已恢复为 3 个原始端点 | **PARTIAL（OCR/VLM 缺）** | `benchmarks/results/p8-model-check-20261129-000152.json` |
| P8.2 跨模型检索 | 两种不同维度真实 Embedding；不同文件独立空间；一次查询同时召回；同维不同模型隔离；旧端点不可用降级 | 合成资料上建立 3 个真实空间：8B/4096、Qwen0.6B/1024、bge-m3/1024。一次查询同时查询 3 个空间，返回历史与地理文档，RRF 后 Reranker 实际生效；bge-m3 与 Qwen0.6B 同维但 profile/表独立；停用 bge-m3 后仅该空间退出并明确提示，其他空间与 BM25 仍返回 | **PASS（技术）** | `benchmarks/results/p8-cross-model-20261128-180349-3profiles.json`；`p8-cross-model-20261128-180233.json` |
| P8.3 检索质量 | ≥30 条人工标注查询；BM25/向量/混合/混合+精排；Recall/HitRate/NDCG/MRR/P50-P95 | 仅完成真实天津语料 BM25-only 冒烟（6 条查询，热态 5.6–9.9 ms）；未建立 30 条人工 qrels，真实天津语料未建向量索引，未跑四组评测 | **BLOCKED** | `retrieval-eval-20261127-131139.json`（合成自测）；真实语料 BM25 冒烟原始结果因含教材原文已移除 |
| P8.4 全书总结 | 一本完整教材；全量阅读；批次成功/排除明确；≥20 知识条目、≥10 原文定位 | 人教版《地理必修第一册》134 页，3/3 批次完成（1–44、45–95、96–134），4 次 LLM 调用，63,818 输入/10,140 输出，8 分 26 秒；成果 5,044 字，54 个引用、49 个不同页码、73 条要点+15 个重点概念；抽查 10 个知识点对应页原文全部命中；成果校验 pass | **PASS（技术+自动抽查）** | `benchmarks/results/p8-p84-task-4e47d41eb3704cc7.json`、`p8-p84-draft-4e47d41eb3704cc7.md`；抽查记录因含教材原文已移除；artifact `f7f3d0a51f6c4694` |
| P8.5 考点分析 | ≥5 套明确来源真题；分离题干/材料/答案/分值；人工核对一套；程序统计次数/年份/分值 | 仅 2 套有文本层真题（2022、2024 备用），5 套目标因 OCR 阻塞。2022 选择题答案 15/15 与答案页一致；首轮 2024 仅 8/15（模型漏抄答案页），修复批处理/综合提示词后重跑，30/30 选择题答案一致，成果校验 pass。知识点统计表由模型生成，**未通过程序重算，且发现分值合计异常，不能作为可靠统计**。 | **PARTIAL** | `p8-p85-task-bac8ece8df554dd5.json`、`p8-p85-draft-bac8ece8df554dd5.md`、`p8-p85-answer-check-20261128-183936.json`；修正版 `p8-p85-corrected-draft-b9dac62fb9804418.md`；artifact `301023b801b341ad` |
| P8.6 教学成果 | 同一批资料生成大纲、复习提纲、试卷、答案解析、评分标准；按课时/题量/总分检查 | 两个成果包（均基于 3 教材+2 真题）：`教学成果包（上）` = 6 课时大纲 + 复习提纲 + 资料限制，校验 pass（课时 6、33 引用）；`教学成果包（下）` = 10 题/50 分试卷 + 答案解析 + 评分标准，校验 pass（题量 10、总分 50、16 引用）。教师逐题内容审阅未完成。 | **PARTIAL（技术通过，人工未审）** | artifact `117d6df8c4e34df7`、`53e875c8c6b54870`；`p8-p86a-draft-b30117d316854a27.md`、`p8-p86b-draft-0e8e78044d044aef.md` |
| P8.7 长篇成果 | 多章节讲义；四格式导出；指定章节重生成且其他章节不变；重复标题定位 | 真实成果 5,468/9,361 字导出 MD/JSON/DOCX/PDF；PDF 5 页、中文可复制、无 `{{ }}` 残留；对 `教学成果包（上）` 的“资料限制”章节真实模型重生成，版本 1→2，另外两个顶层章节内容哈希不变，复核校验仍 pass；重复标题定位由既有测试覆盖。 | **PASS（技术）** | `.p8data/exports/p8/*.md|json|docx|pdf`；本文 §2.4 |
| P8.8 OCR | 有授权扫描页；云 OCR 识别、单页重识别与缓存；已有文本不重复 OCR | 未配置 OCR；扫描真题仍为待 OCR；仅有适配层/解析测试 | **BLOCKED** | `tests/test_documents.py` |
| P8.9 任务恢复 | 真实多批次暂停、退出、重启、继续；已完成批次不重复调用 | 真实 DeepSeek 全量任务 4 批：完成第 1–2 批后暂停；退出安装版进程并重启；任务保持 paused，恢复后只处理剩余 2 批并综合；总用量 5 次 = 4 批 + 1 次综合，未重复调用前两批；最终 completed | **PASS** | `benchmarks/results/p8-resume-20261128-180703.json` |
| P8.10 教师启动体验 | Windows 双击启动、WebUI、首次配置、选目录、索引、真实任务、导出、退出 | 最终安装包已重建/安装：窗口模式启动 `/api/health` 200；第二次启动仍只有 1 个进程；安装版此前已完成真实模型任务与四格式导出；最终包内含答案抽取提示词修复。未完成完整鼠标点击全流程（浏览器自动化步骤被用户中止）；未签名、未在干净 VM 测试 | **PARTIAL** | `dist/installer/EduCore_Setup_0.1.0.exe`（SHA256 `326c10b8…b19ae`）；`dist/installer/install-final-20261128.log`；打包内 `prompts/synthesis.md` 已含修复 |
| P8.11（附）macOS | Apple Silicon 构建、安装、中文、签名/公证 | 无真机，未运行 | **NOT_RUN** | `.github/workflows/` 仅配置 |

> 重要说明：P8.2/P8.4/P8.5/P8.6/P8.9 的实测使用了助手临时代建的 `sf-deepseek-v32`、`sf-embed-06b`、`sf-bge-m3` 端点；这些调用证据是真实发生的，但相关临时端点已在 2026-11-29 按用户要求全部删除，默认 LLM 已恢复为用户原来的 d1api `glm-5.3-flash`。因此这些结果不能按“用户原配置模型的验收”理解。

### 2.1 真实天津语料与模型范围

- 本地索引：46 个文档、0 失败、153.1 秒；17 个有文本层（10 册教材、2 份课标、2022 真题、2024 备用文本 PDF、3 份 Markdown），29 个待 OCR；2197 个文本块。
- 本轮上云范围严格限定为用户授权的 5 个文档：3 本人教版教材 + 2022/2024 两套文本真题；未把其余 41 个天津文件发送给云模型。
- 真实语料本地 BM25 冒烟：6 条查询，热态 5.6–9.9 ms；结果命中真实教材/课标页码；因当时未建向量索引，结果明确降级为 BM25。
- 真实语料建向量索引不在本轮执行；P8.2 的三空间验证使用合成文档 + 真实 Embedding 模型，不能用它冒充真实教材语义质量。

### 2.2 P8.4 全书总结证据

- 任务 `4e47d41eb3704cc7`，文档 `555b664b82f6440c`（人教版 地理必修第一册，134 页）。
- 批次：`[1–44]`、`[45–95]`、`[96–134]`，全部 `completed`，失败 0；任务状态 `completed`，`error=None`。
- 用量：4 次 LLM（3 批 + 1 综合），63,818 输入 / 10,140 输出；实际耗时约 8 分 26 秒。
- 成果：5,044 字；校验 `overall=pass`（标题、10 章节、空标题、占位内容、54 个引用均可解析）。
- 覆盖抽查：73 条知识要点 + 15 个“重点概念”；49 个不同引用页码；抽查 10 个知识点（天体系统、类地行星、太阳辐射、莫霍界面、对流层、水循环、喀斯特、土壤、台风、遥感）在对应页原文全部命中（10/10）。
- 限制：这是自动抽查，不是教师逐页审阅；部分图表 OCR 伪影已在成果“资料限制”中标注。

### 2.3 P8.5 真题分析与答案核对（含发现的问题）

- 首轮任务 `bac8ece8df554dd5`：2 套真题，2/2 批次完成，3 次 LLM（14,928 输入 / 8,607 输出），成果 8,657 字；校验 pass。
- 答案核对：2022 选择题 **15/15** 与答案页一致；2024 选择题仅 **8/15**，第 3、4、6、10、11、12、13 题答案与源答案页不一致。证据：`p8-p85-answer-check-20261128-183936.json`。
- 根因：首轮批次笔记只保留了 2024 答案页的前两题，综合阶段对缺失答案进行了推断。已修复：
  - `prompts/full_batch.md` 要求答案页逐题写入 `evidence`，不得只概括前几题；
  - `prompts/synthesis.md` 要求答案只能逐字取自笔记，缺失题写“答案未在批次中提供”，不得推断。
- 修复后重跑任务 `b9dac62fb9804418`：2/2 批次完成，3 次 LLM（16,063 输入 / 9,987 输出），成果 9,361 字；2022 与 2024 选择题答案均 **15/15**（30/30），`artifact 301023b801b341ad` 校验 pass。
- 仍未通过的部分：
  - 只有 2 套文本真题；P8.5 要求至少 5 套，其余需 OCR。
  - 知识点统计表由模型生成，分值与次数未通过程序重算；表内“地球运动 2024 T14”等对应关系存在错位，不能作为可靠统计。
  - 尚未由教师逐题核对题干/材料/答案。
- 因此 P8.5 记 `PARTIAL`，不能宣称“考点统计通过”。

### 2.4 P8.6 教学成果与 P8.7 导出

- `教学成果包（上）`（artifact `117d6df8c4e34df7`，任务 `b30117d316854a27`）：
  - 11/11 批次完成（3 教材 + 2 真题），12 次 LLM，188,458 输入 / 20,536 输出，约 21 分钟；
  - 6 课时大纲 + 复习提纲 + 资料限制；校验 pass（6 课时、33 个引用）；
  - 真实模型局部重生成“资料限制”章节：版本 2，另外两个顶层章节内容哈希不变，校验仍 pass。
- `教学成果包（下）`（artifact `53e875c8c6b54870`，任务 `0e8e78044d044aef`）：
  - 11/11 批次完成，12 次 LLM，188,585 输入 / 20,206 输出，约 17 分 41 秒；已计价估算 $0.1316；
  - 10 题、总分 50 分、答案解析、评分标准；校验 pass（题量 10、总分 50、16 个引用）。
  - 已知展示问题：该成果生成于“无 H1 时标题回退”修复之前，标题取了指令前缀；修复已加入最终包，后续成果会回退为“试卷与答案解析”。
- 导出：两个成果均导出 MD/JSON/DOCX/PDF 到 `.p8data/exports/p8/`；DOCX 约 42 KB、无 `{{ }}` 残留；PDF 各 5 页、中文可复制；文件大小与回读结果见 §6。

### 2.5 P8.2 / P8.9 证据摘要

- P8.2：在合成资料上建立真实空间 `Qwen3-Embedding-8B/4096`、`Qwen3-Embedding-0.6B/1024`、`BAAI/bge-m3/1024`；一次查询 `debug.profiles` 三项均被查询（候选 6/4/5），命中来自历史与地理文档，`reranked=true`；停用 bge-m3 后仅该空间给出“端点已停用，该索引暂不可用”，其余空间与 BM25 仍返回；恢复后再次三空间查询且无降级。证据文件同时保存恢复前后的 profile 列表。
- P8.9：任务 `9cb5735203e1460d`，4 批真实全量任务；完成 2 批后 `pause` → `paused`；停止安装版进程并重启 → 仍为 `paused`；`resume` → 完成剩余 2 批 + 综合，最终 `completed`；用量 5 次（4 批 + 1 综合），未重复调用已完成批次。

## 3. 本轮修复与回归

| 修复 | 改动 | 验证 |
|---|---|---|
| 推理模型综合空内容 | `EndpointConfig.output_budget` 支持 `extra.max_output_tokens`；OpenAI 兼容适配器支持 `extra.enable_thinking`；空内容且 `finish_reason=length` 时明确提示预算耗尽 | `test_llm_sends_thinking_toggle_only_when_configured`、`test_synthesis_uses_reasoning_output_budget`、`test_synthesis_reports_exhausted_budget` |
| 重试后旧错误残留 | `TaskRepo.set_status(..., clear_error=True)`；重试/继续清空旧错误 | `test_task_retry_action_has_running_event_loop` 断言 `error is None` |
| 真题答案漏抄 | 批处理提示词要求逐题保留答案行；综合提示词禁止推断缺失答案 | 2022 15/15；修复后 2024 15/15（30/30） |
| “答案解析”重复计题 | `_ANSWER_SECTION_MARKERS` 增加“答案解析” | `test_answer_analysis_heading_is_not_double_counted` |
| 无括号引用漏识别 | `citations` 支持 `《文档》第 N 页` 裸引用并去重；`strip_citations` 同步移除 | `test_bare_citations_are_recognized_and_stripped` |
| 无 H1 成果标题取指令前缀 | 无 H1 时使用短首行/类型默认标题，跳过“题量/总分”等表单行 | `test_artifact_title_falls_back_when_markdown_has_no_h1` |
| 加粗课时声明漏识别 | 课时声明匹配前去除 Markdown 强调符 | `test_validator_reads_bold_lesson_total` |
| 无控制台启动崩溃 | uvicorn `log_config=None`；无 stderr 时仅文件日志 | `test_launcher.py` 两项；安装版健康检查 |
| 界面测试复用已保存密钥 | `/api/models/test` 支持 `key_endpoint_id`；前端传已存端点 ID | `test_inline_test_reuses_stored_key`；真实连接 200 |

回归结果（2026-11-28，最终包构建前）：

```
uv run pytest -q       → 79 passed
uv run ruff check      → All checks passed
npm run build          → tsc + vite 成功
```

## 4. 最终安装包

- 文件：`dist/installer/EduCore_Setup_0.1.0.exe`（约 144 MB）。
- SHA256：`326c10b8f6e24cee1d6eb26b99ddb6e220044bf74141122d4aa29ed5d16b19ae`。
- 安装日志：`dist/installer/install-final-20261128.log`，`Installation process succeeded`。
- 最终包验证：窗口模式启动 `/api/health` 200；第二次启动仍只有 1 个进程；包内 `prompts/synthesis.md` 已含答案抽取修复；模型端点/单价/默认 LLM 保留。
- 未验证：安装包未签名；干净 Windows VM、完整鼠标点击流程、macOS 真机与公证仍未执行。

## 5. 剩余缺口与需要用户/外部条件

1. **OCR**：云 OCR 的 URL、模型名、Key（用户表示稍后自填）。没有它，29 个扫描文档无法进入 P8.5/P8.8；五套真题目标无法完成。
2. **P8.3 检索质量**：需要至少 30 条人工标注查询与真实天津语料向量索引；本轮只有 6 条 BM25 冒烟。
3. **P8.5 统计**：需要把考点统计改为程序可重算的结构化数据，并由教师核对至少一套完整试卷；当前模型统计表不可信。
4. **P8.6 人工审阅**：两个成果包通过自动校验，但题干、答案、评分标准尚未由教师逐题审阅。
5. **P8.10**：完整 UI 点击流程、干净 VM、安装/卸载/升级、未签名安装包的用户提示。
6. **macOS**：Apple Silicon 真机、构建、中文路径、签名/公证均 `NOT_RUN`。
7. **费用**：DeepSeek 单价已配置；Qwen Embedding/Reranker、d1api 无公开单价，费用只能部分估算，不能宣称“完整费用已核算”。

## 6. 证据路径

> 注：为控制第三方教材/真题版权风险，公开仓库移除了含原文摘录的原始结果文件；对应结论与指标仍保留在本文档。

- P8 进度与任务：`.p8data\tasks\`（真实语料数据目录，本地生成，不随仓库分发）。
- P8.4：`benchmarks/results/p8-p84-task-4e47d41eb3704cc7.json`、`p8-p84-draft-4e47d41eb3704cc7.md`；抽查记录因含教材原文已移除。
- P8.5：`p8-p85-task-bac8ece8df554dd5.json`、`p8-p85-draft-bac8ece8df554dd5.md`、`p8-p85-answer-check-20261128-183936.json`、`p8-p85-corrected-task-b9dac62fb9804418.json`、`p8-p85-corrected-draft-b9dac62fb9804418.md`。
- P8.6/P8.7：`p8-p86a-task-b30117d316854a27.json`、`p8-p86a-draft-b30117d316854a27.md`、`p8-p86b-task-0e8e78044d044aef.json`、`p8-p86b-draft-0e8e78044d044aef.md`；导出目录 `.p8data/exports/p8/`。
- P8.2：`benchmarks/results/p8-cross-model-20261128-180233.json`、`p8-cross-model-20261128-180349-3profiles.json`。
- P8.9：`benchmarks/results/p8-resume-20261128-180703.json`。
- 真实 BM25 冒烟：原始结果因含教材原文已移除；指标见 `docs/PERFORMANCE.md`。
- 安装包：`dist/installer/EduCore_Setup_0.1.0.exe`、`dist/installer/install-final-20261128.log`。
- 模型与单价：`%LOCALAPPDATA%\EduCore\EduCore-Data\config\settings.json`、`.p8data\config\settings.json`（密钥不在文件中）。

**最终判定：P8 技术链路已真实跑通并有可复核证据；正式业务验收仍未完成。不得把 P8.5 的模型统计表、P8.6 的成果内容或 P8.10 的 API 等价操作写成“教师人工验收通过”。**