"""OpenAI GPT-4o 多模态识别 Provider"""
import base64
import logging
import mimetypes
from typing import Any, Dict, Optional

import httpx

from app.ai.base_provider import (
    AIRecognitionProvider, RecognitionElements, parse_elements_json,
    MultimodalImage, MultimodalResponseError, prepare_multimodal_images,
    validate_multimodal_arguments, validate_multimodal_text, TextCompletion,
)
from app.ai.prompts import build_prompt
from app.config import settings

logger = logging.getLogger(__name__)

# 提示词统一在 app/ai/prompts.py 构建（唯一事实源），本模块不再内嵌副本


class OpenAIProvider(AIRecognitionProvider):
    """OpenAI GPT-4o API 实现"""
    supports_joint_images = True

    async def complete_multimodal(
        self, images, prompt, system=None, **kwargs,
    ) -> str:
        return (await self.complete_multimodal_result(images, prompt, system, **kwargs)).content

    async def complete_multimodal_result(
        self,
        images: list[MultimodalImage],
        prompt: str,
        system: Optional[str] = None,
        *,
        max_tokens: int = 1500,
        temperature: float = 0.3,
        json_object: bool = True,
    ) -> TextCompletion:
        """单个chat请求的user content包含全部图片及各自ID。

        协议依据：https://developers.openai.com/api/docs/guides/images-vision
        不改变既有单图识别、模型配置或解析口径。
        """
        validate_multimodal_arguments(prompt, system, max_tokens, temperature, json_object)
        prepared = prepare_multimodal_images(images)
        content: list[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image_id, data_url in prepared:
            content.extend([
                {"type": "text", "text": f"image_id={image_id}"},
                {"type": "image_url", "image_url": {"url": data_url}},
            ])
        messages: list[Dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": content})
        payload: Dict[str, Any] = {
            "model": self.model, "messages": messages,
            "max_tokens": max_tokens, "temperature": temperature,
        }
        if json_object:
            payload["response_format"] = {"type": "json_object"}
            content.append({"type": "text", "text": "Return a complete JSON object only."})
        timeout = httpx.Timeout(float(settings.AI_REQUEST_TIMEOUT_SECONDS), connect=20.0, write=60.0, pool=20.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = await client.post(self.text_endpoint(), headers=self.text_headers(), json=payload)
            response.raise_for_status()
            result = response.json()
        try:
            choice = result["choices"][0]
            if choice.get("finish_reason") in ("length", "content_filter"):
                raise MultimodalResponseError("联合视觉返回被截断")
            result_text = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, AttributeError):
            raise MultimodalResponseError("联合视觉响应结构不合法") from None
        raw_usage=result.get('usage')
        usage={key:raw_usage[key] for key in ('prompt_tokens','completion_tokens','total_tokens')
            if type(raw_usage.get(key)) is int and raw_usage[key]>=0} if isinstance(raw_usage,dict) else None
        return TextCompletion(validate_multimodal_text(result_text,json_object=json_object),usage or None,
            result.get('model'),choice.get('finish_reason'))

    def __init__(self):
        self.api_key = settings.AI_API_KEY
        self.base_url = settings.AI_API_BASE_URL or "https://api.openai.com/v1"
        self.model = "gpt-4o"

    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """调用 OpenAI GPT-4o API"""
        try:
            with open(image_path, "rb") as f:
                image_b64 = base64.b64encode(f.read()).decode("utf-8")
            media_type = mimetypes.guess_type(image_path)[0] or "image/jpeg"

            async with httpx.AsyncClient(timeout=float(settings.AI_REQUEST_TIMEOUT_SECONDS), follow_redirects=False, trust_env=False) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": build_prompt(metadata, lang="en")},
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": f"data:{media_type};base64,{image_b64}"},
                                    },
                                ],
                            }
                        ],
                        "max_tokens": 1000,
                    },
                )
                response.raise_for_status()
                result = response.json()

            content = result["choices"][0]["message"]["content"]
            elements = self._parse_response(content)
            elements.source = "ai"
            elements.ai_provider = self.get_provider_name()
            elements.confidence = None  # 模型未返回置信度：不编造数字，前端显示「未评估」
            return elements

        except Exception as e:
            logger.error("GPT-4o 识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析 GPT-4o 返回内容 —— 共用实现，与其余供应商同一份口径。

        解析失败会抛 RecognitionParseError（由上层记为失败任务）；
        **不再返回空结果**：那等于把"没解析出来"伪装成"识别成功但什么都没看到"。
        """
        return parse_elements_json(content)

    def get_provider_name(self) -> str:
        return "gpt-4o"

    def is_available(self) -> bool:
        return bool(self.api_key)
