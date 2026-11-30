# 实现状态与验收记录

> 更新时间：2026-11-28
> 原则：只记录**实际执行并验证**的结果；未执行项标注 `NOT_RUN`，部分验证标注 `PARTIAL`，外部条件缺失标注 `BLOCKED`。
> 2026-11-30 规划检查点为 P8 部分接受，继续集中收敛。见[项目总计划](../PROJECT_MASTER_PLAN.md)与[P8 续建任务书](P8_CONTINUATION_TASKBOOK.md)。临时端点清理后的记录见 [P8 真实业务验收记录](P8_ACCEPTANCE.md)。

## 1. 阶段状态

| 阶段 | 状态 | 实际完成 | 验证证据 |
|---|---|---|---|
| P0 工程与模型网关 | 完成 | Python 3.12/uv 锁依赖、FastAPI、SQLite 迁移、模型适配（LLM/Embedding/Reranker/OCR/VLM）、连接测试、React 基础页面与模型设置、CI | pytest、ruff、真实进程启动、`/api/health`、前端构建、无头浏览器截图 |
| P1 资料与文档 | 完成 | 文件夹/单文件导入、增量扫描、PDF/MD/OCR JSON/图片解析、OCR 适配与页面缓存、结构感知切分、FTS5+jieba+trigram、资料管理 UI 与原文阅读 | 单元/集成测试；500/5000 页实测；界面截图 |
| P2 多模型检索 | 完成（结构） | 每 EmbeddingProfile 独立 LanceDB 表、按范围路由查询编码器、RRF、Reranker、父级/相邻扩展、降级提示；向量重建 | 两空间（同维度不同模型）联合检索测试；端点移除后 BM25 降级测试；在线降级实测 |
| P3 Agent 与处理 | 完成（结构） | Pydantic AI Agent + 文档工具、三种模式、批次全量阅读、检查点、暂停/继续/取消/重试、SSE、任务中心 | 假模型完成三类任务；暂停恢复；进程重启恢复；批次覆盖与事件断言 |
| P4 成果与导出 | 完成 | 统一结构、版本化编辑、章节局部重生成、确定性校验、MD/DOCX/JSON/PDF 导出、成果管理 UI | 四种格式回读；PDF 中文文本可复制；局部重生成保留其他章节 |
| P5 WebUI | 完成（功能） | 六个一级页面全部接真实接口；SSE 任务事件；资料选择、目录树/原文、检索详情、成果编辑导出、模型与索引状态、深浅色 | 无头浏览器渲染检查（工作台/资料/阅读器/检索设置/成果/暗色）；打包版 UI 实测 |
| P6 打包 | 完成（本机） | Windows onedir 构建、启动器单实例、退出控制、PDF 浏览器回退、Inno Setup 安装包、macOS CI 配置 | 打包版实机启动、扫描、检索、退出；安装包已构建并静默安装/启动/单实例/导出验证；干净 VM 与 macOS 真机未验证 |
| P7 测试与交付 | 完成（范围内） | 自动化测试、S/M 合成基准、检索评测脚本、用户指南、状态与 P8 验收表 | 见下 |
| P8 真实业务验收 | 大部分通过（正式业务未完成） | 真实 LLM/Embedding/Reranker 已接通；P8.2/P8.4/P8.7/P8.9 技术验收通过；P8.1/P8.5/P8.6/P8.10 部分通过；P8.3/P8.8 仍阻塞；最终 Windows 安装包已重建并验证 | `docs/P8_ACCEPTANCE.md`；真实模型调用、真实教材/真题任务、跨维度检索、暂停重启均有 JSON/文件证据 |

### P8 当前状态摘要（2026-11-28）

- **P8 当时的真实调用**包括 d1api `glm-5.3-flash`、SiliconFlow `DeepSeek-V3.2`（`enable_thinking=false`）、`Qwen3-Embedding-8B/0.6B`、`bge-m3`、`Qwen3-Reranker-8B`。11 月 29 日的 P8 记录显示，临时 DeepSeek LLM 和两组临时 Embedding 端点已按用户要求清理，保留用户原始端点。历史费用只部分可估算。
- **真实资料已按授权范围使用**：用户授权“3 本教材 + 2 套真题”上云。P8.4 用人教版必修第一册完成 134 页全书总结；P8.5 用 2022/2024 两套文本真题；P8.6 用同一批 3 教材+2 真题生成大纲、复习提纲、试卷、答案解析与评分标准。其余 41 个天津文件未外发。
- **已通过的项**：P8.2 三真实向量空间同时召回、同维隔离、端点停用降级；P8.4 全书覆盖与 10 处原文抽查；P8.7 四格式导出与局部重生成隔离；P8.9 真实任务暂停→退出→重启→继续且未重做批次。
- **部分通过**：P8.1 缺 OCR/VLM；P8.5 只有 2 套真题且统计表未程序重算，但答案 30/30 已修正；P8.6 自动校验通过但教师逐题审阅未做；P8.10 安装/启动/单实例/真实任务/导出已验证，完整鼠标 UI 流程与干净 VM 未做。
- **仍阻塞**：P8.3 缺 30 条人工 qrels 与真实语料向量评测；P8.8 云 OCR 未配置；macOS 无真机。
- **不能宣称**：P8.5 的模型统计表、P8.6 的成果内容、P8.10 的 API 等价操作都不等于教师人工验收通过。逐项证据见 [`P8_ACCEPTANCE.md`](P8_ACCEPTANCE.md)。

## 2. 测试与检查

```
uv run pytest --collect-only -q  → 79 项收集（2026-11-28）
uv run pytest -q                 → 79 passed
uv run ruff check                → All checks passed
npm run build                    → tsc + vite 成功
```

说明：P8 新增测试覆盖稳定章节 ID、旧结构回退、额外同级标题拒绝、DOCX 模板、启动器单实例、推理预算、重试清错、答案章节计题、裸引用与标题回退等；`tests/test_artifacts.py` 26 项全部通过。并行修改期间曾出现一次 `test_partial_failure_and_retry` 时序偶发，最终整套回归以 79 passed 为准。

关键测试覆盖：

- SQLite 迁移、KV、用量；模型网关工具调用/批量嵌入/精排/重试/维度校验。
- PDF/MD/OCR JSON 解析、目录与页码、结构切分、FTS 查询转义。
- 增量：新增/修改/删除/**重命名**；当前版本过滤；单文档重索引。
- 检索：两个同维度不同模型的独立空间、RRF、精排、端点删除后的降级、向量重建。
- 任务：全量阅读完成与检查点、部分失败与重试、精准 Agent（Pydantic AI TestModel）、
  混合模式、暂停/继续、**进程重启后继续**且不重做已完成批次。
- 成果：结构解析、章节替换、引用/总分校验、MD/DOCX/JSON/PDF 回读、PDF 浏览器 CLI 回退、接口流程。

## 3. 集中验收对照（工程书 AC01–AC21）

| ID | 状态 | 说明 |
|---|---|---|
| AC01 空库启动 | PASS | 全新数据目录无任何内置课程/教材/题库；界面为空的引导状态 |
| AC02 文件组织 | PASS | 多文件夹、单文件夹多学科混排均通过扫描/检索测试；不要求课程分类 |
| AC03 输入格式 | PASS | PDF/MD/OCR JSON 解析、章节与页码定位在测试与合成资料上通过；图片可进入待 OCR 状态 |
| AC04 OCR | NOT_RUN | 适配层（HTTP/CLI/Paddle 风格解析）、页面缓存、单页重识别代码存在；**未配置真实 OCR 服务**，未实测识别质量 |
| AC05 增量更新 | PASS | 新增/修改/删除/重命名测试；只返回当前有效版本；不改原件 |
| AC06 多模型索引 | PASS（技术） | 合成资料上建立 3 个真实 Embedding 空间（8B/4096、Qwen0.6B/1024、bge-m3/1024），一次查询同时召回，RRF/Reranker 生效；同维不同模型隔离、端点停用降级均实测；真实天津语料未建向量索引 |
| AC07 更换模型 | PASS | 更换 LLM/Reranker 不触发重嵌入；更换 Embedding 保留旧索引；向量重建可用 |
| AC08 模型不可用 | PASS | 删除旧端点后该空间退出向量检索、原文仍经 BM25 返回、界面明确降级（测试+在线） |
| AC09 精准检索 | PARTIAL | 合成标记 Top-1 100%（20/20），专题 Hit Rate@5（查询级命中，4/5）；无人工参考答案语料，真实语义检索未验证 |
| AC10 全量阅读 | PASS（技术） | 真实 DeepSeek 对 134 页人教版教材完成 3/3 批次全量阅读，54 引用、10 处原文抽查全部命中；教师逐页审阅未做 |
| AC11 混合研究 | PARTIAL | 全量批次 + Agent 检索的综合流程在假模型下完成；真实模型未验证 |
| AC12 考点统计 | PARTIAL | 2 套文本真题完成答案逐题核对（30/30）；模型生成的知识点统计表未程序重算且存在错位，不能作为可靠统计；5 套目标受 OCR 阻塞 |
| AC13 教学大纲 | PASS（技术） | 真实 3 教材+2 真题生成 6 课时大纲，校验 pass（6 课时、33 引用）；教师内容审阅未做 |
| AC14 智能出卷 | PASS（技术） | 真实资料生成 10 题/50 分试卷+答案解析+评分标准，校验 pass（题量 10、总分 50）；逐题人工审阅未做 |
| AC15 长篇成果 | PASS | 分章结构、版本化编辑、局部重生成只改目标章节（测试） |
| AC16 导出 | PASS | MD/DOCX/JSON/PDF 均生成并回读；中文表格与分页；PDF 文本可搜索/复制 |
| AC17 任务恢复 | PASS | 真实 DeepSeek 4 批任务：完成 2 批后暂停→退出→重启→恢复，只处理剩余 2 批+综合，用量 5 次，未重做；假模型回归仍通过 |
| AC18 用户体验 | PARTIAL | 空库→添加目录（系统选择器或路径）→索引→检索→成果预览/导出均可无命令行完成；任务生成需真实模型，未验证 |
| AC19 本地性 | PASS | 数据/索引/日志/成果均在本机；仅请求用户配置的模型端点；无遥测 |
| AC20 Windows | PARTIAL | Windows 11 本机 portable onedir 与 Inno Setup 安装版实测启动/健康检查/单实例/导出/退出；安装包已构建并静默安装；未在干净虚拟机测试，安装包未签名 |
| AC21 macOS | NOT_RUN | 无 Apple Silicon 真机；仅提供 CI 构建配置，未运行、未签名/公证 |

## 4. 未完成与限制

### 未验证（需要外部条件）

- 真实 OCR / VLM 未配置；扫描真题未识别（P8.8 `BLOCKED`）。
- P8.3：30 条人工标注 qrels、真实天津语料向量索引与四组检索评测未执行（`BLOCKED`）。
- P8.5：仅 2 套文本真题，知识点统计未程序重算；教师逐题核对未做（`PARTIAL`）。
- P8.6：成果通过自动校验，但题干/答案/评分标准未由教师逐题审阅（`PARTIAL`）。
- P8.10：完整鼠标 UI 点击流程、干净 VM 安装/卸载/升级、未签名安装包提示未做（`PARTIAL`）。
- macOS 构建、真机安装、中文目录、签名与公证（`NOT_RUN`）。
- L（5 万页）/XL（20 万页）档与复杂扫描件、表格、公式、图表保真度。

### 已实现/已验证的 P8 修复

- 基准指标更名：`topic_hit_rate_at_5`（专题查询级命中率）与 `marker_recall_at_5`（标记页级 Recall）；旧 `topic_recall_at_5` 字段已从脚本与文档移除。
- 成果校验器新增课时表格求和与题量实际计数（`sum_lesson_hours` 跳过合计/小计行；`count_questions` 排除答案/解析/注意事项，嵌套子问题不重复计）；测试 `test_validator_sums_lesson_table_and_counts_questions`、`test_validator_checks_lessons_and_question_count`。
- 成果章节使用稳定 ID `s0/s1/...`；`section_locations` / `replace_section_by_id` 支持重复标题唯一定位，旧结构读取时自动重解析回退。
- 局部重生成拒绝模型返回的额外同级或更高级标题（`_validate_regenerated_content`），避免破坏其他章节。
- `synthesis` 与 `synthesis_merge` 结果缓存：相同笔记与配置恢复时复用，测试 `test_synthesis_result_is_cached`。
- DOCX 自定义模板（`{{ title }}` / `{{ body }}`，可选 `{{ date }}`）已开放到导出界面，测试 `test_docx_custom_template`，安装版实机导出并打开验证。
- 启动器单实例：再次启动复用健康实例并打开现有 WebUI，不产生第二个服务；安装版第二次启动实测约 2.7 秒退出。
- 推理模型综合空内容：支持 `extra.max_output_tokens` 与 `extra.enable_thinking`，输出预算耗尽时给出明确错误；新增 3 项测试。
- 重试残留旧错误：`set_status(clear_error=True)`，重试/继续清空 `error`；回归测试断言。
- 真题答案漏抄：批处理提示词要求逐题保留答案行，综合提示词禁止推断缺失答案；2024 答案由 8/15 修正到 15/15，合计 30/30。
- 成果校验：“答案解析”章节不再重复计题；支持无括号 `《文档》第 N 页` 引用；无 H1 时标题回退到类型默认标题；新增 3 项测试。
- Windows 安装包 `dist/installer/EduCore_Setup_0.1.0.exe`（约 144 MB，Inno Setup 6.7.3，SHA256 `326c10b8…b19ae`）已重建、静默安装并实机验证。

### 已知实现限制

- 精准检索模式的暂停只在当前 Agent 调用结束后生效；不保存半程对话，继续会重新执行该轮。
- 任务费用仅在端点配置价格时估算；无价格时界面不显示费用，也不虚构。
- DOCX 自定义模板生成的章节追加在模板原有内容之后；`{{ body }}` 段落本身被移除，不支持在模板任意位置精确插入。
- 旧向量行在“更换 Embedding → 重建 → 版本裁剪”组合下可能残留（不影响检索正确性，因按当前版本过滤）。
- 打包版 PDF 导出依赖本机 Edge/Chrome；开发版优先 Playwright。
- 安装包未签名；Windows SmartScreen 可能提示，正式分发前需要代码签名与干净虚拟机验证。

### 依赖与替换记录

- `regex==2026.11.24` 缺 win_amd64 wheel → 约束 `<2026.11.24`（uv.lock 固定 2026.11.23）。
- PDF 渲染：开发用 Playwright（Edge 通道）；打包版通过系统浏览器 `--print-to-pdf` 回退，避免捆绑 Chromium。
- 中文 FTS：SQLite 无内置中文分词 → jieba 预分词 + FTS5；trigram 作为补充查询路径。

## 5. 构建物与证据

| 项目 | 路径 |
|---|---|
| Windows portable | `dist/EduCore/EduCore.exe`（onedir，529 MB） |
| Windows 安装包 | `dist/installer/EduCore_Setup_0.1.0.exe`（约 144 MB；本地验证证据，不随源码提交） |
| 安装日志 | `dist/installer/install2.log`（Inno Setup 6.7.3，静默安装成功，开始菜单快捷方式已创建） |
| 安装版导出证据 | `.devdata/logs/educore.log`、`.devdata/template.docx`、`.devdata/artifacts/c2b1a3e9d3c440ae/示例教案：秦统一与郡县制_c2b1a3e9.docx` / `.pdf` |
| 前端构建 | `frontend/dist` |
| 规模基准原始结果 | `benchmarks/results/summary-*.json`（最新：`summary-20261127-150522.json`） |
| 检索评测结果 | `benchmarks/results/retrieval-eval-20261127-131139.json` / `.md`、`eval-qrels-synthetic.json` |
| P8 验收记录 | `docs/P8_ACCEPTANCE.md` |
| 截图 | `.devdata/shots/`（开发数据目录，不随产品发布） |
| 合成资料 | `.samples/`（仅测试，不内置到产品） |

打包版实测：`frozen=true`，lancedb 0.41.0 / pyarrow 26.0.1 / pypdfium2 / jieba 等可用；Playwright 按计划未打包；
添加 5 个合成文档、扫描完成、BM25 检索与降级提示正常；`/api/system/quit` 1 秒内停止进程。

安装版实测（2026-11-27）：静默安装到 `%LOCALAPPDATA%\Programs\EduCore`，开始菜单快捷方式存在；安装版启动、`/api/health`、退出通过；
第二次启动复用现有实例（单进程，约 2.7 秒退出）；安装版 DOCX 模板导出与 PDF（Edge 回退）导出实际打开验证通过。安装包与安装目录为本地验证证据，不随源码提交。
