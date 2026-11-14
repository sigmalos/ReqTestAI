"""真实 LLM 冒烟测试：默认跳过，使用 `uv run pytest -m live` 运行（会消耗少量 token）。"""

import pytest

from reqtestai.config import get_settings
from reqtestai.engine.analyzer import analyze_requirements
from reqtestai.engine.generator import generate_for_requirement
from reqtestai.llm.client import LLMClient

from .fake_llm import LIBRARY_TEXT

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not get_settings().model_api_key, reason="未配置 MODEL_API_KEY")]


async def test_live_analysis_and_generation():
    llm = LLMClient.from_settings()
    res = await analyze_requirements(llm, LIBRARY_TEXT)
    reqs = res.model.requirements
    assert len(reqs) >= 3 and all(r.id.startswith("REQ-") for r in reqs)
    limit = next(r for r in reqs if "5" in r.description)
    gen = await generate_for_requirement(llm, limit, reqs, use_review=False)
    assert gen.scenarios and gen.cases
    assert any(c.type.value == "boundary" for c in gen.cases)
    assert all(c.requirement_ids for c in gen.cases)
