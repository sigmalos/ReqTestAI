"""命令行入口：

    reqtestai serve [--host 127.0.0.1 --port 8000 --reload]
    reqtestai run requirements.md [--preset full] [--out result.json]   # 不启动 Web，直接运行流水线
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


def _serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("reqtestai.main:app", host=args.host, port=args.port, reload=args.reload)


def _run(args: argparse.Namespace) -> None:
    from .engine.pipeline import ABLATION_PRESETS, run_pipeline, summarize_calls
    from .llm.client import LLMClient

    text = Path(args.file).read_text("utf-8")
    llm = LLMClient.from_settings(model=args.model)

    def progress(pct: float, msg: str) -> None:
        print(f"[{pct:5.1f}%] {msg}", file=sys.stderr, flush=True)

    result = asyncio.run(run_pipeline(llm, text, ABLATION_PRESETS[args.preset], progress))
    payload = result.model_dump_json(indent=2)
    if args.out:
        Path(args.out).write_text(payload, "utf-8")
        print(f"结果已写入 {args.out}", file=sys.stderr)
    else:
        print(payload)
    stats = summarize_calls(result.llm_calls)
    cov = result.coverage
    print(json.dumps({"cases": len(result.test_cases), "coverage": cov.coverage_rate if cov else None,
                      "seconds": result.total_seconds, **stats}, ensure_ascii=False), file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="reqtestai", description="ReqTestAI 命令行工具")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve", help="启动 Web 服务")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    p.set_defaults(func=_serve)

    p = sub.add_parser("run", help="对需求文件直接运行流水线")
    p.add_argument("file")
    p.add_argument("--preset", default="full", choices=["full", "v1_direct", "v2_structured", "v3_structured_quality"])
    p.add_argument("--model", default=None)
    p.add_argument("--out", default=None)
    p.set_defaults(func=_run)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
