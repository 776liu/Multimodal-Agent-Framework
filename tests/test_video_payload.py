"""视频提交负载形状（2026-11-10 平台视频接口换代后的契约）

MiniMax-H3 上线同一批公告里改了 /v1/video/submit 的入参：
新增 duration / resolution / ratio / images，旧的 image_size、negative_prompt 失效。
首帧条件从裸 `image` 字段改成 `images: [{url, role: "first_frame"}]`。

这条契约一旦写错不会报错，只会静默退化成纯文生视频（参考图被忽略），
所以用测试把请求体钉死：少参数、多废参数都要能被发现。
"""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.llm_client import LLMClient

SUBMIT_URL = "https://api.siliconflow.cn/v1/video/submit"
STATUS_URL = "https://api.siliconflow.cn/v1/video/status"


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


def _run_video_call(image_url: str = ""):
    """跑一次视频调用，返回实际提交的 payload"""
    client = LLMClient()
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        if url == STATUS_URL:
            return _FakeResponse({
                "status": "Succeed",
                "results": {"videos": [{"url": "https://example.com/v.mp4"}]},
            })
        sent.update(json or {})
        return _FakeResponse({"requestId": "req-1"})

    # 轮询间隔置 0，避免测试白等
    with patch.object(LLMClient, "VIDEO_POLL_INTERVAL", 0), \
            patch("src.core.llm_client.requests.post", side_effect=fake_post):
        response = client.call(
            model_name="MiniMaxAI/MiniMax-H3",
            endpoint=SUBMIT_URL,
            api_key="stub",
            prompt="一只橘猫在窗台上打哈欠",
            output_type="video",
            image_url=image_url,
        )
    return sent, response


def test_text_to_video_payload():
    sent, response = _run_video_call()
    assert response.status == "SUCCESS"
    assert response.data.url == "https://example.com/v.mp4"

    assert sent["model"] == "MiniMaxAI/MiniMax-H3"
    assert sent["prompt"] == "一只橘猫在窗台上打哈欠"
    # H3 必填的生成参数，缺省时平台按默认值走，但显式传更可控
    assert sent["duration"] == LLMClient.VIDEO_DURATION
    assert sent["resolution"] == "768p"
    assert sent["ratio"] == "16:9"
    # 纯文生视频不应带首帧
    assert "images" not in sent


def test_image_to_video_uses_images_role():
    sent, response = _run_video_call(image_url="https://example.com/first.png")
    assert response.status == "SUCCESS"
    assert sent["images"] == [
        {"url": "https://example.com/first.png", "role": "first_frame"}
    ]


def test_legacy_params_are_gone():
    """image / image_size 已被平台忽略，代码里不应再发（发了只会让人误以为生效）"""
    sent, _ = _run_video_call(image_url="https://example.com/first.png")
    assert "image" not in sent
    assert "image_size" not in sent
    assert "negative_prompt" not in sent
