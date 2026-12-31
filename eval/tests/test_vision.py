"""视觉基线 / 多模态 provider 的离线单元测试（不联网、不需要 ffmpeg）。

运行：
    backend\\.venv\\Scripts\\python.exe -m pytest eval/tests -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from eval.ceqa import providers, vision  # noqa: E402
from eval.ceqa.systems import ClipAssets  # noqa: E402


# ---------------------------------------------------------------------------
# providers：图片消息 & usage 累计
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _fake_llm_payload(text: str = "答案", prompt: int = 100, completion: int = 10) -> dict:
    return {
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
        "model": "fake-vl",
    }


def test_attach_images_pure_text_compatibility():
    messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]
    out = providers.attach_images(messages, None)
    assert out[1]["content"] == "hi"
    assert messages[1]["content"] == "hi"  # 不修改入参
    out2 = providers.attach_images(messages, [])
    assert out2[1]["content"] == "hi"


def test_attach_images_appends_image_url_parts():
    messages = [{"role": "user", "content": "看图答题"}]
    uris = ["data:image/jpeg;base64,AAAA", "data:image/jpeg;base64,BBBB"]
    out = providers.attach_images(messages, uris)
    content = out[-1]["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "看图答题"}
    assert [p["image_url"]["url"] for p in content[1:]] == uris
    assert all(p["type"] == "image_url" for p in content[1:])
    # 原消息未被改写
    assert messages[0]["content"] == "看图答题"


def test_encode_image_data_uri_bytes_and_passthrough(tmp_path):
    raw = b"\xff\xd8\xff\xe0fakejpeg"
    uri = providers.encode_image_data_uri(raw, mime="image/jpeg")
    assert uri.startswith("data:image/jpeg;base64,")
    assert providers.encode_image_data_uri(uri) == uri
    jpg = tmp_path / "x.jpg"
    jpg.write_bytes(raw)
    assert providers.encode_image_data_uri(jpg).startswith("data:image/jpeg;base64,")


def test_provider_chat_multimodal_usage_and_cost(monkeypatch):
    captured: dict = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["payload"] = json
        captured["headers"] = headers
        return _FakeResponse(_fake_llm_payload(prompt=100, completion=10))

    monkeypatch.setattr(providers.httpx, "post", fake_post)
    prov = providers.OpenAICompatibleProvider(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="fake-vl",
        price_per_1k_cny=0.001,
    )
    resp = prov.chat(
        [{"role": "user", "content": "问题"}],
        images=["data:image/jpeg;base64,AAAA"],
        temperature=0.0,
        max_tokens=32,
    )
    content = captured["payload"]["messages"][-1]["content"]
    assert captured["payload"]["model"] == "fake-vl"
    assert captured["url"].endswith("/chat/completions")
    assert isinstance(content, list) and content[0]["type"] == "text"
    assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,AAAA"
    assert resp["prompt_tokens"] == 100 and resp["completion_tokens"] == 10
    assert resp["n_images"] == 1
    assert resp["cost_cny"] == pytest.approx((100 + 10) / 1000 * 0.001)
    assert prov.total_usage["calls"] == 1
    assert prov.total_usage["prompt_tokens"] == 100
    assert prov.total_usage["cost_cny"] == pytest.approx(0.00011)
    # 第二次纯文本调用：content 仍是 str，usage 继续累加
    prov.chat([{"role": "user", "content": "文本"}])
    assert prov.total_usage["calls"] == 2
    assert prov.total_usage["prompt_tokens"] == 200


def test_provider_chat_unavailable_raises():
    prov = providers.OpenAICompatibleProvider(base_url="", api_key="", model="")
    with pytest.raises(providers.ProviderError):
        prov.chat([{"role": "user", "content": "x"}])


# ---------------------------------------------------------------------------
# vision：prompt / 类属性 / 帧缓存
# ---------------------------------------------------------------------------
class _Item:
    question = "小黄人生活在什么世界？"


def test_vision_class_attributes_and_prompts():
    assert vision.B1Vision.key == "b1v"
    assert vision.B1Vision.name == "B1_vision_mllm"
    assert vision.B3Vision.key == "b3v"
    assert vision.B3Vision.name == "B3_vision_only"
    assets = ClipAssets(
        clip="mooc_short",
        segments=[{"start": 0.0, "end": 2.5, "text": "这是转写内容"}],
    )
    meta = {"clip": "mooc_short", "frames": [{"index": 1, "t": 2.5}, {"index": 2, "t": 7.5}]}
    b1 = vision.B1Vision(provider=None)
    messages = b1._messages(_Item(), assets, meta)
    text = messages[-1]["content"]
    assert "这是转写内容" in text
    assert "小黄人生活在什么世界？" in text
    assert "2.5" in text and "7.5" in text
    b3 = vision.B3Vision(provider=None)
    text3 = b3._messages(_Item(), assets, meta)[-1]["content"]
    assert "这是转写内容" not in text3
    assert "小黄人生活在什么世界？" in text3


def test_frames_cache_meta_shape():
    metas = {clip: vision.load_frames_meta(clip) for clip in vision.VIDEO_PATHS}
    missing = [clip for clip, meta in metas.items() if not meta]
    if missing:
        pytest.skip(f"帧缓存未生成: {missing}（先运行 vision.py frames）")
    for clip, meta in metas.items():
        assert meta["n_frames"] == vision.FRAME_COUNT
        assert meta["width"] == vision.FRAME_WIDTH
        assert len(meta["frames"]) == vision.FRAME_COUNT
        for frame in meta["frames"]:
            assert Path(frame["path"]).exists()
            assert Path(frame["path"]).stat().st_size > 0
            assert 0 <= float(frame["t"]) <= float(meta["duration_sec"])


def test_extract_frames_is_idempotent(monkeypatch):
    """缓存有效时不应再调用 ffmpeg/ffprobe。"""
    clip = "mooc_short"
    video = vision.VIDEO_PATHS[clip]
    if not video.exists() or not vision.load_frames_meta(clip):
        pytest.skip("mooc_short 帧缓存不存在")
    def _boom(*args, **kwargs):
        raise AssertionError("缓存有效时不应调用外部命令")

    monkeypatch.setattr(vision, "_run", _boom)
    monkeypatch.setattr(vision, "probe_duration", _boom)
    meta = vision.extract_frames(clip, video)
    assert meta["n_frames"] == vision.FRAME_COUNT
