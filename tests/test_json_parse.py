"""模型输出 JSON 提取的回归（2026-12-04「空计划」事故）

事故现场实测：deepseek-ai/DeepSeek-V3 先输出一段思维链（带 `</think>` 收尾），
再给 JSON。旧实现 `json.loads(整段)` 必崩 → TaskRouter 吞成"空计划" →
任务在最开头 FAILED，日志里却看不到任何模型报错。

本文件钉住三种"话术漂移"：
1. 思维链前缀（成对标签 / 只有闭标签的残段）；
2. Markdown 围栏；
3. 思维链里夹示例 JSON（必须抠出正文那个，而不是把示例和正文粘一起）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.json_parse import (
    extract_json_object,
    load_json_from_text,
    strip_reasoning,
)

PLAN_JSON = '{"intent": "single_text", "subtasks": [{"step": 1, "capability": "text-generation", "prompt": "描述一只橘猫"}]}'

# 复刻事故现场：思维链（含示例 JSON）+ 孤立闭标签 + 正文 JSON
REAL_FAILURE = (
    "**检查是否需要拆解子任务：**\n"
    "- 只有一个步骤：文本生成。\n"
    "- 示例：{\"intent\": \"single_text\", \"subtasks\": [{\"step\": 1}]}\n"
    "</think>\n" + PLAN_JSON
)


def test_paired_think_block_is_stripped():
    raw = "<think>先想一想</think>\n" + PLAN_JSON
    assert strip_reasoning(raw).startswith("{")
    data = load_json_from_text(raw)
    assert data["intent"] == "single_text"


def test_dangling_close_tag_strips_whole_prefix():
    """事故现场：只有 </think>，前面整段都是思维链"""
    data = load_json_from_text(REAL_FAILURE)
    assert data is not None
    assert data["intent"] == "single_text"
    assert data["subtasks"][0]["capability"] == "text-generation"


def test_markdown_fence_still_supported():
    raw = "```json\n" + PLAN_JSON + "\n```"
    assert load_json_from_text(raw)["intent"] == "single_text"


def test_example_json_inside_reasoning_does_not_confuse_extractor():
    """思维链里的示例 JSON 只是噪声：必须取正文那一个"""
    text = strip_reasoning(REAL_FAILURE)
    picked = extract_json_object(text)
    assert picked == PLAN_JSON


def test_truncated_json_returns_none():
    """模型被 max_tokens 截断时，宁可失败也不要吐出半截对象"""
    raw = '<think>想</think>{"intent": "single_text", "subtask'
    assert load_json_from_text(raw) is None


def test_plain_text_without_json_returns_none():
    assert load_json_from_text("抱歉，我无法完成该请求。") is None


def test_reviewer_verdict_survives_reasoning_prefix():
    from src.core.agents.reviewer_agent import ReviewerAgent

    raw = ('<think>这条文案写得还行，给 4 分</think>\n'
           '{"score": 4, "issues": []}')
    parsed = ReviewerAgent._parse_verdict(raw)
    assert parsed is not None
    score, issues = parsed
    assert score == 4
    assert issues == []


def test_llm_client_strips_reasoning_from_text_output():
    """文本分支的入口清洗：思维链不得进入用户可见文本/下游产物"""
    from unittest.mock import patch
    from src.core.llm_client import LLMClient

    class _Resp:
        status_code = 200
        text = "ok"

        def json(self):
            return {"choices": [{"message": {"content":
                    "<think>嗯，用户想要一段描写…</think>\n橘猫在窗台上打哈欠。"}}]}

    with patch("src.core.llm_client.requests.post", return_value=_Resp()):
        resp = LLMClient().call(
            model_name="deepseek-ai/DeepSeek-V3",
            endpoint="https://api.siliconflow.cn/v1/chat/completions",
            api_key="stub", prompt="写一段", output_type="text")

    assert resp.status == "SUCCESS"
    assert resp.data.content == "橘猫在窗台上打哈欠。"
    assert "用户想要" not in resp.data.content
