"""测试用例相似度去重。"""

from __future__ import annotations

from ..metamodel import CaseStatus, TestCase, TestCaseRecord
from .textsim import normalize, seq_ratio

DUPLICATE_THRESHOLD = 0.88


def data_signature(case: TestCase) -> str:
    return "|".join(sorted(normalize(f"{d.name}={d.value}") for d in case.test_data if d.value.strip()))


def case_signature(case: TestCase) -> str:
    return " ".join([*case.preconditions, *case.steps, case.expected_result])


def is_duplicate(a: TestCase, b: TestCase, threshold: float = DUPLICATE_THRESHOLD) -> bool:
    """同类型、关联需求有交集的前提下：
    - 输入数据相同：前置条件 + 步骤 + 预期结果相似度达到阈值即视为重复；
    - 输入数据不同：测试的是不同取值（如边界值 4/5/6），仅当标题与内容几乎完全一致时才视为重复。
    """
    if a.type != b.type or not set(a.requirement_ids) & set(b.requirement_ids):
        return False
    if data_signature(a) == data_signature(b):
        return seq_ratio(case_signature(a), case_signature(b)) >= threshold - 0.1
    return (seq_ratio(a.title, b.title) >= 0.95
            and seq_ratio(case_signature(a), case_signature(b)) >= threshold + 0.07)


def find_duplicates(cases: list[TestCase], threshold: float = DUPLICATE_THRESHOLD) -> dict[str, str]:
    """返回 {重复用例编号: 保留的原用例编号}，先出现者保留。"""
    dup: dict[str, str] = {}
    kept: list[TestCase] = []
    for c in cases:
        original = next((k for k in kept if is_duplicate(c, k, threshold)), None)
        if original is not None:
            dup[c.id] = original.id
        else:
            kept.append(c)
    return dup


def mark_duplicates(cases: list[TestCaseRecord], threshold: float = DUPLICATE_THRESHOLD) -> int:
    candidates = [c for c in cases if c.status != CaseStatus.invalid]
    for c in candidates:  # 重新判定前先复位
        if c.status == CaseStatus.duplicate:
            c.status, c.duplicate_of = CaseStatus.active, None
    dup = find_duplicates(candidates, threshold)
    for c in candidates:
        if c.id in dup:
            c.status, c.duplicate_of = CaseStatus.duplicate, dup[c.id]
    return len(dup)
