"""ReqTestAI 对比实验与消融实验运行脚本（选题报告第 7 章）。

用法（在 backend 目录下执行，以使用项目虚拟环境）：

    uv run python ../experiments/run_experiments.py                      # 全部案例、全部版本
    uv run python ../experiments/run_experiments.py --cases library --variants C_full,B_direct
    uv run python ../experiments/run_experiments.py --judge-model GLM-5.3-Flash
    uv run python ../experiments/run_experiments.py --reuse results/20261114-xxxx   # 只重新评估/汇总

实验版本与选题报告的对应关系：
    A_manual              实验组 A：人工设计（读取 experiments/manual/<案例>.json，需小组成员手工完成）
    B_direct              实验组 B：LLM 直接生成          = 消融“版本一”（无结构化、无歧义检测、无覆盖反馈）
    v2_structured         消融“版本二”：仅需求结构化
    v3_structured_quality 消融“版本三”：结构化 + 歧义检测
    C_full                实验组 C：本工具完整版本        = 消融“完整版本”
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from reqtestai.config import get_settings
from reqtestai.engine.pipeline import ABLATION_PRESETS, PipelineResult, run_pipeline, summarize_calls
from reqtestai.evaluation import evaluate_run
from reqtestai.llm.client import LLMClient
from reqtestai.metamodel import TestCaseRecord

ROOT = Path(__file__).resolve().parent
DATASETS = ROOT / "datasets"
MANUAL = ROOT / "manual"

VARIANTS = {
    "B_direct": "v1_direct",
    "v2_structured": "v2_structured",
    "v3_structured_quality": "v3_structured_quality",
    "C_full": "full",
}
LABELS = {
    "A_manual": "A 人工设计", "B_direct": "B LLM 直接生成", "C_full": "C 本工具（完整）",
    "v2_structured": "版本二：仅结构化", "v3_structured_quality": "版本三：结构化+歧义检测",
}


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", file=sys.stderr, flush=True)


def load_case(key: str) -> tuple[str, dict]:
    d = DATASETS / key
    return (d / "requirements.md").read_text("utf-8"), json.loads((d / "reference.json").read_text("utf-8"))


async def run_variant(case: str, variant: str, text: str, model: str, out: Path) -> PipelineResult:
    path = out / "raw" / case / f"{variant}.json"
    if path.exists():
        log(f"{case}/{variant}: 复用已有生成结果")
        return PipelineResult.model_validate_json(path.read_text("utf-8"))
    llm = LLMClient.from_settings(model=model)
    t0 = time.perf_counter()
    log(f"{case}/{variant}: 开始生成（{model}）")
    result = await run_pipeline(llm, text, ABLATION_PRESETS[VARIANTS[variant]])
    log(f"{case}/{variant}: 完成，{len(result.test_cases)} 条用例，{time.perf_counter() - t0:.0f}s")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=1), "utf-8")
    return result


async def evaluate_variant(case: str, variant: str, text: str, reference: dict, result: PipelineResult | None,
                           judge_model: str, out: Path) -> dict | None:
    path = out / "eval" / case / f"{variant}.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    judge = LLMClient.from_settings(model=judge_model)
    judge.temperature = 0
    if variant == "A_manual":
        manual_file = MANUAL / f"{case}.json"
        data = json.loads(manual_file.read_text("utf-8"))
        cases = [TestCaseRecord.model_validate({**c, "source": "manual"}) for c in data["test_cases"]]
        minutes = data.get("design_minutes")
        res = await evaluate_run(judge, text, reference, cases=cases,
                                 seconds=minutes * 60 if minutes else None)
    else:
        assert result is not None
        res = await evaluate_run(
            judge, text, reference, cases=result.test_cases, model=result.requirement_model,
            issues=result.issues if result.options.use_quality_check else None,
            seconds=result.total_seconds, llm_stats=summarize_calls(result.llm_calls),
        )
        if result.coverage:
            res["metrics"]["tool_reported_coverage"] = result.coverage.coverage_rate
            res["metrics"]["tool_type_coverage"] = result.coverage.type_coverage_rate
        res["metrics"]["feedback_rounds"] = result.feedback_rounds
    res["metrics"]["judge_calls"] = summarize_calls(judge.records)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    log(f"{case}/{variant}: 评估完成 有效率={res['metrics'].get('case_validity')}% "
        f"需求覆盖={res['metrics'].get('requirement_coverage')}% 测试点覆盖={res['metrics'].get('test_point_coverage')}%")
    return res


async def run_case(case: str, variants: list[str], model: str, judge_model: str, out: Path,
                   skip_judge: bool) -> dict[str, dict]:
    text, reference = load_case(case)
    results: dict[str, dict] = {}
    for v in variants:
        if v == "A_manual":
            if not (MANUAL / f"{case}.json").exists():
                log(f"{case}/A_manual: 未找到 manual/{case}.json，跳过人工组")
                continue
            result = None
        else:
            try:
                result = await run_variant(case, v, text, model, out)
            except Exception as exc:
                log(f"{case}/{v}: 生成失败 {exc}")
                continue
        if skip_judge:
            continue
        try:
            ev = await evaluate_variant(case, v, text, reference, result, judge_model, out)
        except Exception as exc:
            log(f"{case}/{v}: 评估失败 {exc}")
            continue
        if ev:
            results[v] = ev["metrics"]
    return results


# --------------------------------------------------------------------------- 汇总
MAIN_METRICS = [
    ("case_validity", "测试用例有效率(%)"), ("requirement_coverage", "需求覆盖率(%)"),
    ("test_point_coverage", "测试点覆盖率(%)"), ("duplicate_rate", "重复用例率(%)"),
    ("total_cases", "用例数"), ("to_confirm_rate", "待确认用例占比(%)"), ("design_seconds", "测试设计耗时(s)"),
    ("llm_calls", "LLM 调用次数"), ("llm_completion_tokens", "输出 tokens"),
]
RQ12_METRICS = [
    ("extraction_accuracy", "需求提取准确率(%)"), ("extracted_requirements", "抽取需求条数"),
    ("identified_issues", "识别问题数"), ("issue_precision", "问题识别准确率(%)"),
    ("issue_precision_strict", "与人工标注一致的比例(%)"), ("issue_recall", "人工标注问题召回率(%)"),
]


def _mean(values: list) -> float | None:
    nums = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.mean(nums), 2) if nums else None


def _fmt(v) -> str:
    return "—" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v))


def summarize(all_results: dict[str, dict[str, dict]], out: Path, meta: dict) -> str:
    variants = [v for v in ["A_manual", "B_direct", "v2_structured", "v3_structured_quality", "C_full"]
                if any(v in r for r in all_results.values())]
    agg = {v: {k: _mean([r[v].get(k) for r in all_results.values() if v in r]) for k, _ in MAIN_METRICS + RQ12_METRICS}
           for v in variants}
    type_keys = sorted({t for r in all_results.values() for m in r.values()
                        for t in m.get("test_point_coverage_by_type", {})})
    for v in variants:
        for t in type_keys:
            agg[v][f"tp_{t}"] = _mean([r[v]["test_point_coverage_by_type"].get(t)
                                       for r in all_results.values() if v in r])

    def table(rows: list[tuple[str, str]], cols: list[str]) -> list[str]:
        lines = ["| 指标 | " + " | ".join(LABELS.get(c, c) for c in cols) + " |", "|---" * (len(cols) + 1) + "|"]
        for key, name in rows:
            lines.append(f"| {name} | " + " | ".join(_fmt(agg[c].get(key)) for c in cols) + " |")
        return lines

    md = [f"# ReqTestAI 实验结果汇总", "",
          f"- 运行时间：{meta['time']}", f"- 生成模型：`{meta['model']}`　裁判模型：`{meta['judge_model']}`",
          f"- 案例：{', '.join(all_results)}（共 {len(all_results)} 个，各指标为案例平均值）",
          "- 指标由裁判模型依据人工编制的参考需求 / 参考测试点 / 参考问题判定，详见 eval/ 下的逐条判定记录；"
          "正式结论前建议人工抽查复核。", ""]
    main_cols = [c for c in ["A_manual", "B_direct", "C_full"] if c in variants]
    md += ["## 1. 对比实验（RQ3 / RQ5）", ""] + table(MAIN_METRICS, main_cols) + [""]
    md += ["## 2. 不同类型测试点的覆盖率（%）", ""] + table([(f"tp_{t}", t) for t in type_keys], main_cols) + [""]
    abl_cols = [c for c in ["B_direct", "v2_structured", "v3_structured_quality", "C_full"] if c in variants]
    md += ["## 3. 消融实验（RQ4）", "", "版本一即实验组 B（无结构化、无歧义检测、无覆盖反馈），完整版本即实验组 C。", ""]
    md += table([m for m in MAIN_METRICS if m[0] not in ("to_confirm_rate",)], abl_cols) + [""]
    rq_cols = [c for c in ["v2_structured", "v3_structured_quality", "C_full"] if c in variants]
    if rq_cols:
        md += ["## 4. 需求理解与问题识别（RQ1 / RQ2）", ""] + table(RQ12_METRICS, rq_cols) + [""]
    md += ["## 5. 分案例明细", "", "| 案例 | 版本 | 用例数 | 有效率 | 需求覆盖 | 测试点覆盖 | 重复率 | 提取准确率 | 问题准确率 | 耗时(s) |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for case, res in all_results.items():
        for v in variants:
            if v in res:
                m = res[v]
                md.append(f"| {case} | {LABELS.get(v, v)} | {_fmt(m.get('total_cases'))} | {_fmt(m.get('case_validity'))} | "
                          f"{_fmt(m.get('requirement_coverage'))} | {_fmt(m.get('test_point_coverage'))} | "
                          f"{_fmt(m.get('duplicate_rate'))} | {_fmt(m.get('extraction_accuracy'))} | "
                          f"{_fmt(m.get('issue_precision'))} | {_fmt(m.get('design_seconds'))} |")
    md.append("")
    text = "\n".join(md)
    (out / "summary.md").write_text(text, "utf-8")
    (out / "summary.json").write_text(json.dumps({"meta": meta, "aggregate": agg, "per_case": all_results},
                                                 ensure_ascii=False, indent=1), "utf-8")
    return text


async def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="ReqTestAI 实验脚本")
    parser.add_argument("--cases", default="all", help="逗号分隔的案例目录名，默认全部")
    parser.add_argument("--variants", default="A_manual,B_direct,v2_structured,v3_structured_quality,C_full")
    parser.add_argument("--model", default=settings.model_name)
    parser.add_argument("--judge-model", default=settings.judge_model)
    parser.add_argument("--parallel-cases", type=int, default=2)
    parser.add_argument("--reuse", default=None, help="复用已有结果目录（已存在的生成/评估结果不会重复调用 LLM）")
    parser.add_argument("--skip-judge", action="store_true")
    args = parser.parse_args()

    cases = sorted(p.name for p in DATASETS.iterdir() if (p / "reference.json").exists()) \
        if args.cases == "all" else args.cases.split(",")
    variants = args.variants.split(",")
    out = Path(args.reuse) if args.reuse else ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    meta = {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": args.model, "judge_model": args.judge_model,
            "cases": cases, "variants": variants}
    log(f"结果目录：{out}")

    sem = asyncio.Semaphore(max(1, args.parallel_cases))

    async def guarded(case: str):
        async with sem:
            return case, await run_case(case, variants, args.model, args.judge_model, out, args.skip_judge)

    results = dict(await asyncio.gather(*(guarded(c) for c in cases)))
    if not args.skip_judge:
        print(summarize(results, out, meta))


if __name__ == "__main__":
    asyncio.run(main())
