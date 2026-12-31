"""CEQA 生成/判分 Provider。

三类实现：
1. OfflineTemplateProvider：无 LLM、确定性抽取式作答（B4/B5 离线 pilot 使用）
2. OpenAICompatibleProvider：httpx 调 OpenAI 兼容 /chat/completions
   （env: ZHIXUE_EVAL_BASE_URL / ZHIXUE_EVAL_API_KEY / ZHIXUE_EVAL_MODEL；
    无 key 时 available()=False，B1—B3 据此 SKIP）
3. Judge：默认规则判分（归一匹配 或 char-F1≥阈值）；有 provider 且显式
   要求时可切 LLM 判分，结果必须记录 judge 名称。

多模态（B1V/B3V）：``chat(..., images=[...])`` 会把图片以 base64 data URI 写入
OpenAI 的 ``image_url`` content part（挂到最后一条 user 消息）；``messages``
本身也可直接传 content list。纯文本旧调用行为不变。
token 用量按 usage 累计到 ``total_usage``，并按 ``ZHIXUE_EVAL_PRICE_PER_1K_CNY``
或构造参数 ``price_per_1k_cny`` 累计成本（``last_cost_cny`` / ``total_usage.cost_cny``）。

本文件不发网络请求，除非显式调用 OpenAICompatibleProvider.chat()。
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Sequence

import httpx

from . import metrics

# ---------------------------------------------------------------------------
# 离线模板 provider
# ---------------------------------------------------------------------------
_ABSTAIN_TEXT = "无法确定：课程片段中未提及。"


class OfflineTemplateProvider:
    """确定性抽取式作答：直接引用检索到的原文片段（不调用任何模型）。"""

    name = "offline-template-v1"
    available_flag = True

    def available(self) -> bool:
        return True

    def generate(self, question: str, contexts: Sequence[str | dict], *, max_chars: int = 120) -> str:
        """返回一句“根据课程内容：<摘录>”；无上下文时返回拒答话术。"""
        snippets: list[str] = []
        for ctx in contexts:
            if isinstance(ctx, dict):
                text = str(ctx.get("text") or ctx.get("answer") or "")
            else:
                text = str(ctx or "")
            text = text.strip()
            if text:
                snippets.append(text)
        if not snippets:
            return _ABSTAIN_TEXT
        head = snippets[0][:max_chars]
        return f"根据课程内容：{head}"


# ---------------------------------------------------------------------------
# OpenAI 兼容 provider
# ---------------------------------------------------------------------------
class ProviderError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 多模态消息辅助（OpenAI 兼容 image_url / data URI）
# ---------------------------------------------------------------------------
def encode_image_data_uri(image: str | Path | bytes, mime: str | None = None) -> str:
    """图片 → ``data:image/...;base64,...``。

    - 已是 ``data:`` URI 时原样返回；
    - 传文件路径时读取字节并按扩展名推断 mime；
    - 传 bytes 时需给 mime，缺省按 jpeg。
    """
    if isinstance(image, str) and image.startswith("data:"):
        return image
    if isinstance(image, (str, Path)):
        path = Path(image)
        raw = path.read_bytes()
        suffix = path.suffix.lower()
        inferred = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".bmp": "image/bmp",
        }.get(suffix, "image/jpeg")
    else:
        raw = bytes(image)
        inferred = "image/jpeg"
    mime = mime or inferred
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def normalize_images(images: Sequence[str | Path | bytes] | None) -> list[str]:
    """把 images 参数统一成 data URI 列表（保持顺序）。"""
    if not images:
        return []
    return [encode_image_data_uri(image) for image in images]


def attach_images(messages: list[dict[str, Any]], images: Sequence[str | Path | bytes] | None) -> list[dict[str, Any]]:
    """把图片挂到**最后一条 user 消息**的 content 列表（OpenAI 多模态格式）。

    - 原 messages 不被修改（返回深拷贝）；
    - content 为 str 时转为 [{"type":"text","text":...}]；
    - content 已是 list 时追加 image_url part；
    - images 为空时原样返回（纯文本旧调用兼容）。
    """
    uris = normalize_images(images)
    if not uris:
        return [dict(m) for m in messages]
    out: list[dict[str, Any]] = []
    for message in messages:
        copied = dict(message)
        content = copied.get("content")
        if isinstance(content, list):
            copied["content"] = list(content)
        else:
            copied["content"] = [{"type": "text", "text": str(content or "")}]
        out.append(copied)
    # 找到最后一条 user；没有则新增
    target: dict[str, Any] | None = None
    for message in reversed(out):
        if message.get("role") == "user":
            target = message
            break
    if target is None:
        target = {"role": "user", "content": []}
        out.append(target)
    parts = target["content"]
    if isinstance(parts, str):  # pragma: no cover - 上面已转 list
        parts = [{"type": "text", "text": parts}]
        target["content"] = parts
    for uri in uris:
        parts.append({"type": "image_url", "image_url": {"url": uri}})
    return out


def _extract_usage(usage: dict[str, Any] | None) -> tuple[int, int]:
    """兼容 OpenAI 新旧 usage 字段名。"""
    usage = usage or {}
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    if prompt is None:
        prompt = usage.get("input_tokens")
    if completion is None:
        completion = usage.get("output_tokens")
    try:
        return int(prompt or 0), int(completion or 0)
    except (TypeError, ValueError):
        return 0, 0


class OpenAICompatibleProvider:
    """最小 OpenAI 兼容客户端（httpx）。

    环境变量：
      ZHIXUE_EVAL_BASE_URL  如 https://api.example.com/v1
      ZHIXUE_EVAL_API_KEY
      ZHIXUE_EVAL_MODEL
    可选：
      ZHIXUE_EVAL_TIMEOUT   默认 60 秒
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        *,
        timeout: float | None = None,
        price_per_1k_cny: float | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("ZHIXUE_EVAL_BASE_URL") or "").rstrip("/")
        self.api_key = api_key or os.environ.get("ZHIXUE_EVAL_API_KEY") or ""
        self.model = model or os.environ.get("ZHIXUE_EVAL_MODEL") or ""
        try:
            self.timeout = float(timeout if timeout is not None else os.environ.get("ZHIXUE_EVAL_TIMEOUT", "60"))
        except ValueError:
            self.timeout = 60.0
        if price_per_1k_cny is None:
            try:
                price_per_1k_cny = float(os.environ.get("ZHIXUE_EVAL_PRICE_PER_1K_CNY", "0") or 0.0)
            except ValueError:
                price_per_1k_cny = 0.0
        self.price_per_1k_cny = float(price_per_1k_cny)
        self.last_usage: dict[str, int] = {}
        self.last_cost_cny: float = 0.0
        self.last_n_images: int = 0
        self.total_usage: dict[str, float] = {
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_cny": 0.0,
        }

    def reset_usage(self) -> None:
        self.total_usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_cny": 0.0}

    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    def describe_unavailable(self) -> str:
        missing = [
            name
            for name, val in (
                ("ZHIXUE_EVAL_BASE_URL", self.base_url),
                ("ZHIXUE_EVAL_API_KEY", self.api_key),
                ("ZHIXUE_EVAL_MODEL", self.model),
            )
            if not val
        ]
        return f"未配置 {', '.join(missing) if missing else 'provider'}（本轮无 API Key，按约定 SKIP）"

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 512,
        images: Sequence[str | Path | bytes] | None = None,
    ) -> dict[str, Any]:
        """OpenAI 兼容 chat；``images`` 会以 image_url(data URI) 挂到最后一条 user 消息。

        messages 也可直接使用 OpenAI 多模态 content 列表（本方法原样透传）。
        """
        if not self.available():
            raise ProviderError(self.describe_unavailable())
        payload_messages = attach_images(messages, images)
        requested_images = len(images or [])
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": payload_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # httpx / JSON 异常统一包装
            raise ProviderError(f"LLM 调用失败: {exc}") from exc
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"LLM 响应格式异常: {data}") from exc
        prompt_tokens, completion_tokens = _extract_usage(data.get("usage"))
        cost_cny = (prompt_tokens + completion_tokens) / 1000.0 * self.price_per_1k_cny
        self.last_usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "n_images": requested_images,
        }
        self.last_cost_cny = round(cost_cny, 6)
        self.last_n_images = requested_images
        self.total_usage["calls"] += 1
        self.total_usage["prompt_tokens"] += prompt_tokens
        self.total_usage["completion_tokens"] += completion_tokens
        self.total_usage["cost_cny"] += cost_cny
        return {
            "text": text.strip(),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "n_images": requested_images,
            "cost_cny": self.last_cost_cny,
            "total_usage": dict(self.total_usage),
            "model": data.get("model") or self.model,
            "raw": data,
        }


# ---------------------------------------------------------------------------
# 判分
# ---------------------------------------------------------------------------
class RuleJudge:
    """规则判分：归一匹配 或 char-F1 ≥ 阈值。"""

    def __init__(self, *, f1_threshold: float = 0.6) -> None:
        self.f1_threshold = f1_threshold
        self.name = f"rule:v1(norm_match|char_f1>={f1_threshold})"

    def match(self, pred: str | None, gold: str | None) -> bool:
        return metrics.answer_match(pred, gold, f1_threshold=self.f1_threshold)


class LLMJudge:
    """LLM 判分（仅在显式配置 provider 且 judge=llm 时使用）。"""

    def __init__(self, provider: OpenAICompatibleProvider) -> None:
        self.provider = provider
        self.name = f"llm:{provider.model}"

    def match(self, pred: str | None, gold: str | None) -> bool:
        prompt = (
            "你是中文课堂问答的判分员。只输出“正确”或“错误”。\n"
            f"参考答案：{gold or ''}\n"
            f"系统答案：{pred or ''}\n"
            "判定标准：系统答案与参考答案语义一致且没有明显事实错误即判“正确”；"
            "若系统答案是合理拒答而参考答案要求回答，判“错误”。"
        )
        out = self.provider.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=8,
        )["text"]
        return "正确" in out or out.strip().lower().startswith(("true", "yes", "correct"))


def build_judge(
    provider: OpenAICompatibleProvider | None = None,
    *,
    mode: str = "rule",
    f1_threshold: float = 0.6,
) -> RuleJudge | LLMJudge:
    """judge=rule 默认规则判分；judge=llm 需 provider available；judge=auto 有 key 用 LLM。"""
    mode = (mode or "rule").lower()
    if mode in ("rule", "rules"):
        return RuleJudge(f1_threshold=f1_threshold)
    if mode == "auto":
        if provider is not None and provider.available():
            return LLMJudge(provider)
        return RuleJudge(f1_threshold=f1_threshold)
    if mode == "llm":
        if provider is None or not provider.available():
            raise ProviderError("judge=llm 需要可用的 OpenAICompatibleProvider（缺少 env 配置）")
        return LLMJudge(provider)
    raise ValueError(f"未知 judge 模式: {mode}")
