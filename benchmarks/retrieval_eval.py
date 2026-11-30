"""Retrieval quality evaluation against human-labelled qrels.

Four configurations are evaluated on the same query set:
  bm25            vector off, reranker off
  vector          BM25 off, reranker off
  hybrid          both recall paths, reranker off
  hybrid_rerank   both recall paths, reranker on

Metrics: Recall@K, HitRate@K, NDCG@K, MRR, latency P50/P95.  Labels must come
from the caller; the script refuses to run without non-empty relevant items and
never invents judgements.

Recall@K counts relevant pages, not documents: a relevant item with
``pages: [42, 43]`` contributes two relevant identities, and a single hit whose
page range covers both pages recalls both of them.  NDCG@K uses binary
page-level gain: a rank contributes at most one gain even when its hit covers
several new relevant pages, while IDCG still uses min(total relevant pages, K).

Dataset schema (JSON):
{
  "name": "天津历史 30 问标注",
  "scope": {"document_ids": [] | null, "source_ids": [] | null},
  "queries": [
    {
      "id": "q01",
      "query": "秦朝推行的地方行政制度",
      "notes": "人工标注依据（教材版本/页码）",
      "relevant": [
        {"document": "中外历史纲要（上）", "pages": [42, 43]},
        {"document": "2023年天津高考历史", "chunk_id": "abc123"}
      ]
    }
  ]
}
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CONFIGS: dict[str, dict[str, bool]] = {
    "bm25": {"use_vector": False, "use_bm25": True, "use_reranker": False},
    "vector": {"use_vector": True, "use_bm25": False, "use_reranker": False},
    "hybrid": {"use_vector": True, "use_bm25": True, "use_reranker": False},
    "hybrid_rerank": {"use_vector": True, "use_bm25": True, "use_reranker": True},
}

_MAX_K = 50  # RetrievalService caps top_k at 50.
_NO_VECTOR_HINTS = (
    "没有可用的向量索引",
    "向量索引不可用",
    "向量空间",
    "旧索引不参与",
    "档案缺失",
    "向量检索失败",
    "查询编码失败",
    "返回维度异常",
)


def load_dataset(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    queries = data.get("queries") or []
    if not queries:
        raise ValueError("数据集没有 queries")
    for query in queries:
        if not query.get("query"):
            raise ValueError(f"查询缺少 query 字段: {query.get('id')}")
        if not query.get("relevant"):
            raise ValueError(f"查询缺少人工相关项: {query.get('id')}")
    return data


def _hit_matches(hit: dict[str, Any], relevant: dict[str, Any]) -> list[str]:
    """Return every relevant identity covered by ``hit``.

    A hit spanning pages 42-43 covers both ``page:doc:42`` and ``page:doc:43``
    for a relevant item declaring ``pages: [42, 43]``.
    """
    chunk_id = relevant.get("chunk_id")
    if chunk_id:
        return [f"chunk:{chunk_id}"] if hit.get("chunk_id") == chunk_id else []

    document = str(relevant.get("document") or "").strip().lower()
    if not document:
        raise ValueError("相关项必须包含 document 或 chunk_id")
    title = str(hit.get("document_title") or "").lower()
    path = str(hit.get("document_path") or "").lower()
    if document not in title and document not in path:
        return []

    pages = relevant.get("pages")
    if pages is None and relevant.get("page") is not None:
        pages = [relevant["page"]]
    if not pages:
        return [f"document:{document}"]
    if isinstance(pages, (int, str)):
        pages = [pages]

    start = hit.get("page_start")
    if start is None:
        start = hit.get("page")
    end = hit.get("page_end")
    if end is None:
        end = start
    if start is None:
        return []
    start_page = int(start)
    end_page = int(end)
    return [
        f"page:{document}:{int(page)}"
        for page in pages
        if start_page <= int(page) <= end_page
    ]


def _relevant_identities(relevant: dict[str, Any]) -> list[str]:
    chunk_id = relevant.get("chunk_id")
    if chunk_id:
        return [f"chunk:{chunk_id}"]
    document = str(relevant.get("document") or "").strip().lower()
    if not document:
        raise ValueError("相关项必须包含 document 或 chunk_id")
    pages = relevant.get("pages")
    if pages is None and relevant.get("page") is not None:
        pages = [relevant["page"]]
    if not pages:
        return [f"document:{document}"]
    if isinstance(pages, (int, str)):
        pages = [pages]
    return [f"page:{document}:{int(page)}" for page in pages]


def _metrics(
    hits: list[dict[str, Any]],
    relevant: list[dict[str, Any]],
    k_values: list[int],
) -> dict[str, Any]:
    identities: list[str] = []
    for item in relevant:
        identities.extend(_relevant_identities(item))
    relevant_ids = list(dict.fromkeys(identities))
    total_relevant = len(relevant_ids)

    matched_positions: list[int] = []
    seen: set[str] = set()
    for rank, hit in enumerate(hits, start=1):
        for item in relevant:
            for identity in _hit_matches(hit, item):
                if identity and identity not in seen:
                    seen.add(identity)
                    matched_positions.append(rank)

    result: dict[str, Any] = {"total_relevant": total_relevant}
    matched_ranks = sorted(set(matched_positions))
    for k in k_values:
        top = [rank for rank in matched_positions if rank <= k]
        recall = len(top) / total_relevant if total_relevant else 0.0
        hit_rate = 1.0 if top else 0.0
        # Page-level binary gain: one gain per rank at most, even if that hit
        # covers several new relevant pages.
        dcg = sum(1.0 / math.log2(rank + 1) for rank in matched_ranks if rank <= k)
        ideal = sum(
            1.0 / math.log2(rank + 1) for rank in range(1, min(total_relevant, k) + 1)
        )
        ndcg = dcg / ideal if ideal else 0.0
        result[f"recall@{k}"] = round(recall, 4)
        result[f"hit_rate@{k}"] = round(hit_rate, 4)
        result[f"ndcg@{k}"] = round(ndcg, 4)
    result["mrr"] = round(1.0 / matched_positions[0], 4) if matched_positions else 0.0
    result["matched"] = len(matched_positions)
    return result


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(len(ordered) * ratio))
    return round(ordered[index], 1)


def _has_no_vector_hint(notes: set[str]) -> bool:
    return any(
        any(hint in note for hint in _NO_VECTOR_HINTS) for note in notes
    )


async def evaluate(
    dataset: dict[str, Any],
    *,
    data_dir: str | None,
    k_values: list[int],
    selected_configs: list[str],
    data_dir_explicit: bool | None = None,
) -> dict[str, Any]:
    from backend.core.runtime import AppRuntime

    requested_k = sorted({int(k) for k in k_values})
    if not requested_k or any(k <= 0 for k in requested_k):
        raise ValueError("K 必须为正整数")
    effective_k = sorted({min(k, _MAX_K) for k in requested_k})
    max_k = max(effective_k)
    explicit_data_dir = (
        data_dir is not None if data_dir_explicit is None else bool(data_dir_explicit)
    )

    runtime = AppRuntime.create(data_dir)
    try:
        retrieval = runtime.retrieval
        assert retrieval is not None
        scope = dataset.get("scope") or {}
        results: dict[str, Any] = {}
        scope_seen = False
        for config_name in selected_configs:
            flags = CONFIGS[config_name]
            per_query: list[dict[str, Any]] = []
            query_debugs: list[dict[str, Any]] = []
            latencies: list[float] = []
            degraded_notes: set[str] = set()
            rerank_missed = 0
            for query in dataset["queries"]:
                started = time.perf_counter()
                response = await retrieval.search(
                    query["query"],
                    document_ids=scope.get("document_ids") or None,
                    source_ids=scope.get("source_ids") or None,
                    top_k=max_k,
                    use_reranker=flags["use_reranker"],
                    use_vector=flags["use_vector"],
                    use_bm25=flags["use_bm25"],
                )
                latency = (time.perf_counter() - started) * 1000
                latencies.append(latency)
                debug = response.get("debug") or {}
                query_debugs.append(debug)
                degraded_notes.update(debug.get("degraded") or [])
                if (debug.get("scope_documents") or 0) > 0 or (
                    debug.get("scope_versions") or 0
                ) > 0:
                    scope_seen = True
                if flags["use_reranker"] and not debug.get("reranked"):
                    rerank_missed += 1
                metrics = _metrics(response["hits"], query["relevant"], effective_k)
                metrics.update(
                    {
                        "id": query.get("id"),
                        "query": query["query"],
                        "latency_ms": round(latency, 1),
                        "returned": len(response["hits"]),
                        "top_pages": [
                            {
                                "document": hit.get("document_title"),
                                "page": hit.get("page_start"),
                                "chunk_id": hit.get("chunk_id"),
                                "score": hit.get("score"),
                            }
                            for hit in response["hits"][:max_k]
                        ],
                    }
                )
                per_query.append(metrics)

            macro: dict[str, float] = {}
            for k in effective_k:
                for metric in ("recall", "hit_rate", "ndcg"):
                    key = f"{metric}@{k}"
                    macro[key] = round(
                        statistics.fmean(item[key] for item in per_query), 4
                    )
            macro["mrr"] = round(statistics.fmean(item["mrr"] for item in per_query), 4)
            macro["latency_p50_ms"] = _percentile(latencies, 0.5)
            macro["latency_p95_ms"] = _percentile(latencies, 0.95)

            status = "PASS"
            reasons: list[str] = []
            profiles_missing = flags["use_vector"] and all(
                not (debug.get("profiles") or []) for debug in query_debugs
            )
            if profiles_missing:
                if flags["use_bm25"]:
                    # Hybrid can still run on BM25; missing vectors are a
                    # quality degradation, not a blocked evaluation.
                    status = "DEGRADED"
                    reasons.append("向量索引不可用，已降级为 BM25 关键词检索")
                elif _has_no_vector_hint(degraded_notes):
                    status = "BLOCKED"
                    reasons.append("所有查询均无可用向量索引：Embedding 或向量索引不可用")
                else:
                    status = "DEGRADED"
                    reasons.append("无法确认向量索引可用性（debug.profiles 为空）")
            elif flags["use_vector"] and any(
                not (debug.get("profiles") or []) for debug in query_debugs
            ):
                status = "DEGRADED"
                reasons.append("部分查询缺少可用向量索引")
            if flags["use_reranker"] and rerank_missed == len(per_query):
                if status == "PASS":
                    status = "DEGRADED"
                reasons.append("Reranker 未生效（未配置或调用失败）")

            results[config_name] = {
                "status": status,
                "flags": flags,
                "reasons": reasons,
                "degraded": sorted(degraded_notes),
                "macro": macro,
                "queries": per_query,
            }

        if not scope_seen:
            empty_reason = "数据目录/范围为空：所有查询的 scope_documents 和 scope_versions 均为 0"
            for data in results.values():
                data["status"] = "BLOCKED"
                data["reasons"] = [empty_reason]

        return {
            "dataset": dataset.get("name") or "unnamed",
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "requested_k": requested_k,
            "effective_k": effective_k,
            "k_values": effective_k,
            "effective_max_k": max_k,
            "data_dir_explicit": explicit_data_dir,
            "query_count": len(dataset["queries"]),
            "configs": results,
        }
    finally:
        await runtime.aclose()


def render_markdown(report: dict[str, Any]) -> str:
    requested_k = report.get("requested_k", report.get("k_values", []))
    effective_k = report.get("effective_k", report.get("k_values", []))
    lines = [
        f"# 检索评测：{report['dataset']}",
        "",
        f"- 生成时间：{report['generated_at']}",
        f"- 查询数：{report['query_count']}；请求 K = {requested_k}；有效 K = {effective_k}",
        "",
        "| 配置 | 状态 | Recall@K | HitRate@K | NDCG@K | MRR | P50/P95 (ms) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, data in report["configs"].items():
        macro = data["macro"]
        k = effective_k
        recall = " / ".join(f"{macro[f'recall@{value}']:.3f}" for value in k)
        hit = " / ".join(f"{macro[f'hit_rate@{value}']:.3f}" for value in k)
        ndcg = " / ".join(f"{macro[f'ndcg@{value}']:.3f}" for value in k)
        lines.append(
            f"| {name} | {data['status']} | {recall} | {hit} | {ndcg} | "
            f"{macro['mrr']:.3f} | {macro['latency_p50_ms']} / {macro['latency_p95_ms']} |"
        )
        if data["reasons"]:
            lines.append(f"| ↳ {name} | {data['status']} | {'；'.join(data['reasons'])} | | | | |")
    if requested_k != effective_k:
        lines.append("")
        lines.append(
            f"- 注意：请求 K 中超过 {_MAX_K} 的值已截断为 {_MAX_K}，"
            "报告只包含实际计算的有效 K 指标。"
        )
    if not report.get("data_dir_explicit", True):
        lines.append("")
        lines.append("- 数据目录：未显式指定 `--data-dir`，使用默认数据目录（data_dir_explicit: false）。")
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "- Recall@K = Top-K 命中的不同相关页/块数 ÷ 该查询全部人工相关项数（多页相关项按页计）。",
            "- HitRate@K = Top-K 是否命中任一相关项（查询级）。",
            "- NDCG@K 使用页级二元 gain：同一名次最多计 1 个增益（即使命中多个新相关页）；"
            "IDCG 按 min(相关页数, K) 计算。MRR 取第一个相关项的名次。",
            "- BLOCKED 表示数据目录/范围为空，或该配置缺少可用的向量索引；"
            "DEGRADED 表示向量缺失时降级为 BM25，或 Reranker 未生效。",
            "- 本报告只基于输入 qrels；没有人工标注的查询不得纳入。",
        ]
    )
    return "\n".join(lines) + "\n"


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"K 必须为正整数：{value}") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError(f"K 必须为正整数：{value}")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EduCore 检索质量评测（四组对照）")
    parser.add_argument("--dataset", required=True, help="qrels JSON 路径")
    parser.add_argument("--data-dir", default=None, help="EduCore 数据目录（含已索引资料）")
    parser.add_argument(
        "--k",
        type=_positive_int,
        nargs="+",
        default=[5, 10],
        help="Recall@K 的 K 值（正整数；超过 50 的截断为 50）",
    )
    parser.add_argument("--configs", nargs="+", choices=list(CONFIGS), default=list(CONFIGS))
    parser.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = parser.parse_args(argv)

    if args.data_dir is None:
        print(
            "警告：未显式指定 --data-dir，使用默认数据目录；报告中 data_dir_explicit=false。",
            file=sys.stderr,
        )

    import asyncio

    dataset = load_dataset(Path(args.dataset))
    report = asyncio.run(
        evaluate(
            dataset,
            data_dir=args.data_dir,
            k_values=sorted(set(args.k)),
            selected_configs=args.configs,
            data_dir_explicit=args.data_dir is not None,
        )
    )
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    json_path = output / f"retrieval-eval-{stamp}.json"
    md_path = output / f"retrieval-eval-{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))
    print(f"JSON: {json_path}\nMarkdown: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
