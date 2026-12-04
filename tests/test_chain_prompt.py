"""链式任务的"文本产物 → 视觉生成"交接（2026-12-04 稻田猫事故）

现场：用户说「写 150 字橘猫窗台打哈欠的写实描写；根据这段描写生成同场景图片」。
结果是：文案很好，图却是一张**稻田风景照**。

原因不是模型不行，而是编排器传给 Image Agent 的 prompt 是 TaskRouter 写的元指令

    根据前一步生成的写实场景描写，生成一张同场景的高质量写实风格图片。

描写文本虽然作为 upstream artifact 传进来了，但 ImageAgent 只读 message.prompt，
于是扩散模型照着"一张同场景图片"这句话自由发挥。

本文件钉住：视觉类 Agent 必须把上游文本拼进 prompt；且不得重复堆叠。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.contracts import Artifact, AgentMessage, TaskContext
from src.core.models import LLMResponse, TaskResult
from src.core.agents.image_agent import ImageAgent
from src.core.agents.video_agent import VideoAgent

SCENE = "橘猫蜷在布满阳光的窗台上，张大嘴打了个长长的哈欠，胡须乱颤，光斑落在琥珀色虹膜上。"
META = "根据前一步生成的写实场景描写，生成一张同场景的高质量写实风格图片。"


class _Router:
    def get_model(self, capability, failed_models=None):
        return {"registered_name": "stub", "model_name": "Tongyi-MAI/Z-Image-Turbo",
                "endpoint": "https://api.siliconflow.cn/v1/images/generations",
                "api_key": "stub", "capability": capability}


class _Client:
    """记录实际发出去的 prompt"""

    def __init__(self):
        self.prompts = []

    def call(self, **kwargs):
        self.prompts.append(kwargs["prompt"])
        if kwargs["output_type"] == "image":
            return LLMResponse(status="SUCCESS", model_name="m",
                               data=TaskResult(type="image", url="https://example.com/i.png"))
        return LLMResponse(status="SUCCESS", model_name="m",
                           data=TaskResult(type="video", url="https://example.com/v.mp4"))


def _msg(prompt, artifacts=None, step=2):
    return AgentMessage(task_id="t", step=step, sender="orchestrator",
                        receiver="image_agent", prompt=prompt,
                        capability="image-generation", artifacts=artifacts or [])


def _text_artifact():
    return Artifact(type="text", content=SCENE)


def test_image_prompt_includes_upstream_scene():
    client = _Client()
    agent = ImageAgent(router=_Router(), llm_client=client)
    agent.execute(_msg(META, [_text_artifact()]), TaskContext(task_id="t"))

    sent = client.prompts[0]
    assert SCENE[:20] in sent, "上游描写必须进入出图 prompt"
    assert META.rstrip("。") in sent


def test_image_prompt_without_upstream_text_is_unchanged():
    client = _Client()
    agent = ImageAgent(router=_Router(), llm_client=client)
    agent.execute(_msg("一只橘猫在窗台上打哈欠"), TaskContext(task_id="t"))
    assert "一只橘猫在窗台上打哈欠" in client.prompts[0]
    assert "场景描写" not in client.prompts[0]


def test_scene_not_duplicated_when_router_already_wrote_it():
    """路由模型直接把画面写进 prompt 时，不要再把同一段粘一遍"""
    client = _Client()
    agent = ImageAgent(router=_Router(), llm_client=client)
    agent.execute(_msg(SCENE, [_text_artifact()]), TaskContext(task_id="t"))
    assert client.prompts[0].count(SCENE[:20]) == 1


def test_video_prompt_includes_upstream_scene():
    client = _Client()
    agent = VideoAgent(router=_Router(), llm_client=client)
    msg = AgentMessage(task_id="t", step=3, sender="orchestrator",
                       receiver="video_agent", prompt="以上一步的图片作为首帧，生成5秒视频。",
                       capability="image-to-video",
                       artifacts=[Artifact(type="image", content="https://example.com/i.png"),
                                  _text_artifact()])
    agent.execute(msg, TaskContext(task_id="t"))

    sent = client.prompts[0]
    assert SCENE[:20] in sent
    assert "首帧" in sent


def test_compose_visual_prompt_edge_cases():
    from src.core.base_agent import BaseAgent

    assert BaseAgent.compose_visual_prompt("", SCENE) == SCENE
    assert BaseAgent.compose_visual_prompt("出图", "") == "出图"
    combined = BaseAgent.compose_visual_prompt("出图", SCENE)
    assert combined.startswith("出图。") and SCENE in combined
