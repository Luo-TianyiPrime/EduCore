# 性能基准（合成数据）

> 日期：2026-11-28
> 本文同时包含两部分：**合成语料 BM25-only 规模基准**（不代表真实教材质量）和 **2026-11-28 真实模型/真实教材任务实测**。两部分分开解读，不把规模基准的数字外推到真实资料。

## 环境

- Windows 11 10.0.26300 x64
- Intel Core Ultra 9 285H / 64 GB（基准未使用 GPU）
- Python 3.12.11（uv 虚拟环境），SQLite 内置 FTS5 + jieba 预分词
- 本轮干净重跑的数据目录位于 C 盘系统临时目录（`%TEMP%\educore-bench-p8`）；复用历史目录的重跑位于 E 盘本地 SSD

## 方法

`benchmarks/run_benchmark.py` 生成含 20 个循环专题、每页唯一 `PAGEMARKn` 标记、
每 25 页一个书签章节的合成 PDF，然后完整执行：

1. 递归扫描 → PDF 解析（pypdfium2 + pdfplumber 坐标）→ 结构感知切分 → FTS5 索引；
2. 20 个唯一标记查询（`PAGEMARKn`）核对 Top-1 是否落在对应页；每个标记查询只有 1 个相关页，因此可同时计算 page-level `marker_recall_at_5`；
3. 5 个专题查询（中文概念）计算 `topic_hit_rate_at_5`（Top-5 是否命中该专题任一页，**查询级命中率，不是 Recall@K**）；
4. 记录检索 P50/P95、数据目录大小。

结果 JSON 字段：`marker_top1_accuracy`、`marker_recall_at_5`、`topic_hit_rate_at_5`（旧版 `topic_recall_at_5` 已更名）。

未配置 Embedding / Reranker / LLM，因此是 **BM25-only** 路径；向量召回与精排的延迟未计入。

## 结果

| 档位 | PDF 页数 | 索引耗时 | 解析+索引速度 | 文本块 | 索引块 | 检索 P50 | 检索 P95 | 标记 Top-1 | 标记 Recall@5 | 专题 Hit Rate@5 | 数据目录 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S | 500 | 5.3 s | 94.3 页/秒 | 1,000 | 500 | 3.8 ms | 13.6 ms | 100% (20/20) | 100% (20/20) | 80% (4/5) | 5.0 MB |
| M | 5,000 | 48.5 s | 103.1 页/秒 | 10,000 | 5,000 | 15.3 ms | 58.0 ms | 100% (20/20) | 100% (20/20) | 80% (4/5) | 68.0 MB |

生成 PDF 本身耗时：500 页 0.22 s；5,000 页 2.69 s（干净目录重建）。

原始结果：`benchmarks/results/summary-20261127-150522.json`（干净输出目录重跑）。
另有一次复用旧 `benchmarks/results/pages-*` 目录的重跑（`summary-20261127-150349.json`），因旧版本与缓存累积，数据目录分别为 23.7 MB / 120.2 MB，不代表干净数据目录体积；上表数据目录列使用干净重跑的 5.0 MB / 68.0 MB。

## 真实天津地理语料本地索引（2026-11-27，BM25-only）

- 语料：`test-data\天津高考地理`（人教版/鲁教版教材 10 册约 1,200 页、2020–2025 真题、2020/2025 课标；43 个文件，635 MB）。
- 结果：只读索引 **46 个文档、0 失败、153.1 秒**；17 个就绪、29 个待 OCR（2020/2021/2025 图片题与答案、2023/2024 扫描 PDF）。未向云端发送内容。
- BM25 冒烟：6 条中文查询，热态 5.6–9.9 ms（首次 406 ms 含 jieba 初始化），命中真实教材/课标页码；原始结果因含教材原文已移除。
- 限制：鲁教版 PDF 文本层有 `(cid:xxxx)` 字体伪影；扫描真题未经 OCR；未配置真实 Embedding/Reranker，因此这不是 P8.3 的标注评测，也不代表语义检索质量。

## 真实模型与真实教材任务实测（2026-11-28）

环境与模型：Windows 11 本机；P8 执行期间临时使用 SiliconFlow `deepseek-ai/DeepSeek-V3.2`（`enable_thinking=false`）、`Qwen/Qwen3-Embedding-8B/0.6B`、`BAAI/bge-m3`、`Qwen/Qwen3-Reranker-8B`；其中 DeepSeek、0.6B 与 bge-m3 为助手代建，已于 2026-11-29 按用户要求删除，当前只保留用户原来的 d1api `glm-5.3-flash`、Qwen3-Embedding-8B、Qwen3-Reranker-8B。真实教材范围：3 本人教版教材 + 2 套天津文本真题；未使用 GPU。

| 任务 | 范围 | 批次数 | LLM 调用 | 输入/输出 token | 耗时 | 结果 |
|---|---|---:|---:|---:|---:|---|
| 全书总结 P8.4 | 人教版地理必修第一册 134 页 | 3/3 完成 | 4 | 63,818 / 10,140 | 约 8 分 26 秒 | 5,044 字，54 引用，校验 pass |
| 真题考点分析（修正版）P8.5 | 2022 + 2024 备用，共 23 页 | 2/2 完成 | 3 | 16,063 / 9,987 | 约 8 分 02 秒 | 9,361 字，答案 30/30，校验 pass；统计表未程序重算 |
| 教学成果包（上）P8.6 | 3 教材 + 2 真题 | 11/11 完成 | 12 | 188,458 / 20,536 | 约 21 分 23 秒 | 大纲+复习提纲，校验 pass（6 课时） |
| 教学成果包（下）P8.6 | 3 教材 + 2 真题 | 11/11 完成 | 12 | 188,585 / 20,206 | 约 17 分 41 秒 | 10 题/50 分试卷+答案解析+评分标准，校验 pass |
| 真实暂停/重启 P8.9 | 5 个合成文档，4 批 | 4/4 完成 | 5 | 5,542 / 3,270 | 暂停+退出+重启+继续 | 未重做已完成批次，最终 completed |

补充：

- P8.4/P8.5 任务发生在配置单价之前，`cost_estimate` 为空；按 DeepSeek 已配置单价折算约 **$0.0475 / $0.0187**。P8.6（下）记录的估算为 **$0.1316**。合计已计价与折算约 **$0.33**，远低于 $10 授权上限；Qwen Embedding/Reranker 和 d1api 单价未公开，未计入。
- P8.2 三空间查询（合成文档）：向量阶段约 0.4–0.75 s，Reranker 阶段约 0.46–5.6 s，整次查询约 0.7–6.0 s；具体见 `benchmarks/results/p8-cross-model-20261128-180349-3profiles.json` 的 `debug.timings_ms`。
- 这些耗时包含真实云模型网络延迟，受端点负载影响，不是本地算法基准；不能作为 SLA 承诺。

## 检索质量评测脚本 `benchmarks/retrieval_eval.py`

面向人工标注 qrels 的四组对照评测：

| 配置 | 召回路径 | Reranker |
|---|---|---|
| `bm25` | BM25 | 否 |
| `vector` | 向量 | 否 |
| `hybrid` | BM25 + 向量 | 否 |
| `hybrid_rerank` | BM25 + 向量 | 是 |

指标：页级 `Recall@K`、查询级 `HitRate@K`、`NDCG@K`、`MRR`、延迟 P50/P95。数据集为 JSON，每个 query 必须提供非空 `relevant`（`document` + `pages`，或 `chunk_id`）；缺少人工相关项时脚本拒绝运行，不伪造标注。

```bash
uv run python benchmarks/retrieval_eval.py \
  --dataset benchmarks/results/eval-qrels-synthetic.json \
  --data-dir <EduCore 数据目录> \
  --k 5 10
```

自测结论（2026-11-27，5 条合成 `PAGEMARK` 标记，仅验证脚本可运行，**不作为验收**）：

- `bm25`：PASS；Recall@5 / HitRate@5 / NDCG@5 / MRR 均为 1.000，P50/P95 为 5.7 / 559.6 ms（样本仅 5 条，延迟不具代表性）。
- `vector`：BLOCKED；所有查询均无向量候选（未配置 Embedding / 无向量索引）。
- `hybrid`、`hybrid_rerank`：未运行；需真实 Embedding 端点与向量索引。

原始报告：`benchmarks/results/retrieval-eval-20261127-131139.json` / `.md`；qrels：`benchmarks/results/eval-qrels-synthetic.json`。

### Recall 与 HitRate 的区别

- **Recall@K**：Top-K 命中的不同相关页/块数 ÷ 该查询全部人工相关项数，按页/块级计算；用于衡量“相关材料找回了多少”。
- **HitRate@K**：Top-K 是否命中至少一个相关项（每次查询为 0 或 1，再取平均），按查询级计算；用于衡量“有多少查询至少找到一条相关材料”。
- 标记查询各只有 1 个相关页，因此本表中的 `marker_recall_at_5` 与 HitRate 数值恰好相同；专题查询的 `topic_hit_rate_at_5` = 4/5 **不是** Recall@5。

## 解读与限制

- 索引速度主要受 pdfplumber 逐页坐标提取限制，约 94–103 页/秒；纯文本 PDF 会更快，扫描件还需 OCR（未测）。
- 专题 **Hit Rate@5** = 4/5 是查询级命中率（5 个专题查询中 4 个至少命中一页），**不是 Recall@5**；真正的 Recall@K 需按每个主题的相关页/相关块集合计算，见 `benchmarks/retrieval_eval.py`。
- 标记查询各只有 1 个相关页，page-level Recall@5 = 20/20；标记 Top-1 = 20/20 说明页码定位与“当前版本”过滤在索引规模增长后仍正确。
- 未测试 L（5 万页）/XL（20 万页）；真实天津语料只做了 BM25 冒烟与 5 个文档的 LLM 任务，未做全库向量检索。
- 真实模型质量：P8.4 做了 10 处原文抽查；P8.5 做了选择题答案 30/30 核对；**Recall/NDCG 尚无人工 qrels 实测**；P8.6 成果未经教师逐题审阅，不作教学质量承诺。

## 可复现命令

```bash
uv run python benchmarks/run_benchmark.py --pages 500 5000
uv run python benchmarks/retrieval_eval.py --dataset <qrels.json> --data-dir <数据目录> --k 5 10
```

规模基准数据写入 `benchmarks/results/pages-<n>/`，可删除后重跑；检索评测输出写入 `benchmarks/results/retrieval-eval-<时间戳>.json` / `.md`。
