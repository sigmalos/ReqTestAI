"""中文文本相似度工具（字符二元组 Jaccard + 序列匹配），用于去重与来源核验。"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_PUNCT = re.compile(r"[\s，。、；：！？,.;:!?\"'“”‘’（）()【】\[\]<>《》\-—_/\\|·…]+")


def normalize(text: str) -> str:
    return _PUNCT.sub("", text or "").lower()


def bigrams(text: str) -> set[str]:
    t = normalize(text)
    if len(t) < 2:
        return {t} if t else set()
    return {t[i : i + 2] for i in range(len(t) - 1)}


def jaccard(a: str, b: str) -> float:
    sa, sb = bigrams(a), bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def seq_ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def contained_in(fragment: str, source: str, threshold: float = 0.8) -> bool:
    """判断 fragment 是否（近似）逐字出现在 source 中。"""
    f, s = normalize(fragment), normalize(source)
    if not f:
        return False
    if f in s:
        return True
    if len(f) > len(s):
        return seq_ratio(f, s) >= threshold
    # 滑动窗口近似匹配
    m = SequenceMatcher(None, s, f, autojunk=False)
    matched = sum(block.size for block in m.get_matching_blocks())
    return matched / len(f) >= threshold
