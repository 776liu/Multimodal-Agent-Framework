"""平台级不可恢复错误的快速失败语义（2026-12-04 视频 403 事故回归）

背景：`task_45b8e457…` 的视频步骤连续两次 403，调用链上看起来像"重试也没救"。
实际原因是平台把 Wan2.2 全系下线，响应体是
    {"code":30003,"message":"Model disabled."}
而 HTTP 层只有一句 403 —— 既无法与"余额不足""Key 失效"区分，
又被 BaseAgent 当成偶发故障换模型重试了一轮（同一个死人）。

本文件锁定三条语义：
1. 30003/30001/401/403 判为 fatal，其他（如 429 限流、503）仍可重试；
2. Agent 层遇 fatal 立即终态：不换模型、不进第二轮调用；
3. 错误原文进 issues 与调用链 detail，排障不必再猜"这是哪种 403"。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.contracts import AgentMessage, TaskContext
from src.core.models import LLMResponse
from src.core.llm_client import LLMClient
from src.core.agents.video_agent import VideoAgent

MODEL_DISABLED_BODY = '{"code":30003,"message":"Model disabled."}'


class _StubRouter:
    """按能力返回模型，并在池子里准备两个备选（模拟"本该换模型重试"）"""

    def __init__(self):
        self.calls = 0

    def get_model(self, capability, failed_models=None):
        self.calls += 1
        failed = list(failed_models or [])
        pool = [
            {"registered_name": f"video-{capability}-a",
             "model_name": "MiniMaxAI/MiniMax-H3",
             "endpoint": "https://api.siliconflow.cn/v1/video/submit",
             "api_key": "stub", "capability": capability},
            {"registered_name": f"video-{capability}-b",
             "model_name": "MiniMaxAI/MiniMax-H3",
             "endpoint": "https://api.siliconflow.cn/v1/video/submit",
             "api_key": "stub", "capability": capability},
        ]
        for model in pool:
            if model["registered_name"] not in failed:
                return model
        return {"error": "no model"}


class _StubLLMClient:
    def __init__(self, response: LLMResponse):
        self.response = response
        self.calls = 0

    def call(self, **kwargs) -> LLMResponse:
        self.calls += 1
        return self.response


def _video_message(step: int = 3) -> AgentMessage:
    return AgentMessage(
        task_id="task_fatal", step=step, sender="orchestrator",
        receiver="video_agent", prompt="一只橘猫在窗台上打哈欠",
        capability="image-to-video",
    )


def test_model_disabled_is_fatal():
    fatal, detail = LLMClient._classify_error(403, MODEL_DISABLED_BODY)
    assert fatal is True
    assert "30003" in detail
    assert "下线" in detail


def test_insufficient_balance_is_fatal():
    fatal, detail = LLMClient._classify_error(
        403, '{"code":30001,"message":"balance is not enough"}')
    assert fatal is True
    assert "余额不足" in detail


def test_rate_limit_stays_retryable():
    fatal, _ = LLMClient._classify_error(
        429, '{"code":50603,"message":"rate limit exceeded"}')
    assert fatal is False


def test_unparsable_body_falls_back_to_http_status():
    # 响应体不是 JSON 时，只能按 HTTP 状态判：403 依旧不可恢复
    fatal, detail = LLMClient._classify_error(403, "<html>forbidden</html>")
    assert fatal is True
    assert "forbidden" in detail


def test_fatal_error_does_not_switch_model():
    router = _StubRouter()
    llm = _StubLLMClient(LLMResponse(
        status="FAILED", error_code=403, model_name="MiniMaxAI/MiniMax-H3",
        fatal=True, detail="平台错误码 30003: Model disabled.",
    ))
    agent = VideoAgent(router=router, llm_client=llm)
    context = TaskContext(task_id="task_fatal", max_retries=2)

    response = agent.execute(_video_message(), context)

    assert response.status == "FAILED"
    assert response.fatal is True
    # fatal 即终态：只调一次模型，只记一条链路，也不消耗重试预算
    assert llm.calls == 1
    assert len(agent.call_chain) == 1
    assert context.attempt.get(3, 0) == 0
    assert agent.call_chain[0].detail.startswith("平台错误码 30003")


def test_fatal_error_surfaces_platform_reason():
    llm = _StubLLMClient(LLMResponse(
        status="FAILED", error_code=403, model_name="MiniMaxAI/MiniMax-H3",
        fatal=True, detail="平台错误码 30003: Model disabled.",
    ))
    agent = VideoAgent(router=_StubRouter(), llm_client=llm)
    response = agent.execute(_video_message(), TaskContext(task_id="task_fatal"))

    joined = " | ".join(response.issues)
    assert "403" in joined
    assert "30003" in joined


def test_retryable_error_still_switches_model():
    """反向对照：普通故障（如 503）不得被误判成 fatal，重试能力不能被改坏"""
    router = _StubRouter()
    llm = _StubLLMClient(LLMResponse(status="FAILED", error_code=503,
                                     model_name="MiniMaxAI/MiniMax-H3"))
    agent = VideoAgent(router=router, llm_client=llm)

    response = agent.execute(_video_message(), TaskContext(task_id="task_fatal",
                                                          max_retries=2))

    assert response.status == "FAILED"
    assert response.fatal is False
    assert llm.calls == 2          # 换第二个模型再试一次
    assert router.calls >= 2
