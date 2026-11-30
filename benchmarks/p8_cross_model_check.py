"""P8.2 cross-model retrieval evidence check.

Requires at least two real embedding profiles with indexed versions.  It runs
one query through the normal retrieval pipeline and records which spaces were
queried, their dimensions, RRF/rerank use and the returned top hits.

This script does not create embeddings or re-index documents; that is done by
the operator through the UI/API after configuring real endpoints.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def run(data_dir: str | None, query: str) -> dict:
    from backend.core.runtime import AppRuntime
    from backend.storage.documents import DocumentRepo
    from backend.storage.embedding_profiles import EmbeddingProfilesRepo

    runtime = AppRuntime.create(data_dir)
    try:
        assert runtime.db is not None
        documents = DocumentRepo(runtime.db)
        profiles = EmbeddingProfilesRepo(runtime.db).list()
        versions = documents.current_versions()
        indexed = [row for row in versions if row["vector_status"] == "ready"]
        used_profiles: dict[str, dict] = {}
        for row in indexed:
            profile_id = row.get("embedding_profile_id")
            if not profile_id:
                continue
            profile = next((item for item in profiles if item["id"] == profile_id), None)
            if profile is None:
                continue
            entry = used_profiles.setdefault(
                profile_id,
                {
                    "profile_id": profile_id,
                    "model": profile["model"],
                    "dimensions": profile["dimensions"],
                    "endpoint_id": profile["endpoint_id"],
                    "versions": 0,
                },
            )
            entry["versions"] += 1

        retrieval = runtime.retrieval
        assert retrieval is not None
        started = time.perf_counter()
        result = await retrieval.search(query, top_k=10)
        elapsed = (time.perf_counter() - started) * 1000
        debug = result.get("debug") or {}
        queried_profiles = debug.get("profiles") or []

        status = "PASS"
        reasons: list[str] = []
        if len(used_profiles) < 2:
            status = "BLOCKED"
            reasons.append(
                "已索引的向量空间少于 2 个；需要分别用两个真实 Embedding 配置索引不同文件"
            )
        dimensions = {entry["dimensions"] for entry in used_profiles.values()}
        if len(used_profiles) >= 2 and len(dimensions) < 2:
            reasons.append("两个向量空间维度相同；P8.2 要求至少两种不同维度（同维度隔离另行验证）")
        if not queried_profiles:
            status = "FAIL" if status == "PASS" else status
            reasons.append("检索未查询任何向量空间，请检查端点与索引状态")
        if any(not item.get("candidates") for item in queried_profiles):
            status = "DEGRADED" if status == "PASS" else status
            reasons.append("部分向量空间召回为 0")

        return {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "query": query,
            "status": status,
            "reasons": reasons,
            "indexed_profiles": list(used_profiles.values()),
            "dimensions": sorted(dimensions),
            "queried_profiles": queried_profiles,
            "reranked": debug.get("reranked"),
            "degraded": debug.get("degraded") or [],
            "latency_ms": round(elapsed, 1),
            "hits": [
                {
                    "document": hit.get("document_title"),
                    "page": hit.get("page_start"),
                    "heading": hit.get("heading"),
                    "score": hit.get("score"),
                }
                for hit in result["hits"]
            ],
        }
    finally:
        await runtime.aclose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P8.2 跨模型检索证据检查")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--query", default="秦统一与郡县制")
    parser.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = parser.parse_args(argv)

    report = asyncio.run(run(args.data_dir, args.query))
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = output / f"p8-cross-model-{stamp}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n状态：{report['status']}；证据：{path}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())