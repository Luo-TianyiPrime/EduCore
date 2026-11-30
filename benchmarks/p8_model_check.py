"""P8.1 real model connectivity and format checks.

Run this only after the user has configured real endpoints (LLM / Embedding /
Reranker / OCR / VLM).  It performs one minimal call per endpoint, records
latency and returned structure, and writes an evidence JSON.  It never prints
or stores API keys.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def run(data_dir: str | None) -> dict:
    from backend.core.runtime import AppRuntime

    runtime = AppRuntime.create(data_dir)
    started_usage = runtime.db.usage_summary()
    started = time.perf_counter()
    results = []
    try:
        gateway = runtime.gateway
        endpoints = [endpoint for endpoint in runtime.config.endpoints if endpoint.enabled]
        for endpoint in endpoints:
            image = None
            if endpoint.kind in {"ocr", "vlm"}:
                from backend.core.models.gateway import make_probe_image

                image = make_probe_image()
            result = await gateway.test_endpoint(endpoint, image=image)
            payload = asdict(result)
            payload["provider"] = endpoint.provider
            payload["base_url"] = endpoint.base_url
            payload["model"] = endpoint.model
            payload["has_api_key"] = bool(endpoint.api_key_ref)
            results.append(payload)
            print(
                f"[{payload['kind']:9}] {payload['endpoint_name']:<28} "
                f"ok={payload['ok']} latency={payload['latency_ms']}ms {payload['detail'][:80]}"
            )
        elapsed = time.perf_counter() - started
        usage_after = runtime.db.usage_summary()
        usage_delta = _usage_delta(started_usage, usage_after)
        return {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "data_dir": str(runtime.paths.root),
            "frozen": bool(getattr(sys, "frozen", False)),
            "endpoint_count": len(endpoints),
            "elapsed_seconds": round(elapsed, 2),
            "results": results,
            "usage_delta": usage_delta,
            "note": (
                "仅记录实际端点返回值；未配置的模型类型不会出现在结果中。"
                "费用按端点配置价格估算，未配置价格则为 null。"
            ),
        }
    finally:
        await runtime.aclose()


def _usage_delta(before: list[dict], after: list[dict]) -> list[dict]:
    before_map = {(row["endpoint_id"], row["model"]): row for row in before}
    delta = []
    for row in after:
        key = (row["endpoint_id"], row["model"])
        previous = before_map.get(key, {})
        delta.append(
            {
                "endpoint_id": row["endpoint_id"],
                "kind": row["endpoint_kind"],
                "model": row["model"],
                "calls": int(row["calls"] or 0) - int(previous.get("calls") or 0),
                "input_tokens": int(row["input_tokens"] or 0)
                - int(previous.get("input_tokens") or 0),
                "output_tokens": int(row["output_tokens"] or 0)
                - int(previous.get("output_tokens") or 0),
                "cost_estimate": row["cost_estimate"],
            }
        )
    return delta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P8.1 真实模型连通性与格式检查")
    parser.add_argument("--data-dir", default=None, help="EduCore 数据目录（含用户模型配置）")
    parser.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = parser.parse_args(argv)

    report = asyncio.run(run(args.data_dir))
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    json_path = output / f"p8-model-check-{stamp}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [item for item in report["results"] if not item["ok"]]
    print(f"\n结果：{len(report['results']) - len(failed)} 通过 / {len(failed)} 失败")
    print(f"证据：{json_path}")
    return 0 if report["results"] and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())