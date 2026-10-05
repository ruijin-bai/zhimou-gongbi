"""通义千问 VL 多模态识别 Provider"""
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


class QwenVLProvider(AIRecognitionProvider):
    """通义千问 VL API 实现"""
    supports_joint_images = True

    async def complete_multimodal(
        self, images, prompt, system=None, **kwargs,
    ) -> str:
        return (await self.complete_multimodal_result(images,prompt,system,**kwargs)).content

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
        """DashScope原生单请求多图，严格读取content=[{text:...}]。

        协议依据：https://www.alibabacloud.com/help/en/model-studio/vision
        json_object用提示与输出校验约束，不假设旧qwen-vl-plus支持JSON模式参数。
        """
        validate_multimodal_arguments(prompt, system, max_tokens, temperature, json_object)
        prepared = prepare_multimodal_images(images)
        content: list[Dict[str, Any]] = [{"text": prompt}]
        for image_id, data_url in prepared:
            content.extend([{"text": f"image_id={image_id}"}, {"image": data_url}])
        if json_object:
            content.append({"text": "Return a complete JSON object only."})
        messages: list[Dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": [{"text": system}]})
        messages.append({"role": "user", "content": content})
        payload = {
            "model": self.model,
            "input": {"messages": messages},
            "parameters": {"max_tokens": max_tokens, "temperature": temperature},
        }
        timeout = httpx.Timeout(float(settings.AI_REQUEST_TIMEOUT_SECONDS), connect=20.0, write=60.0, pool=20.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                f"{self.base_url}/services/aigc/multimodal-generation/generation",
                headers=self.text_headers(), json=payload,
            )
            response.raise_for_status()
            result = response.json()
        try:
            choice = result["output"]["choices"][0]
            if choice.get("finish_reason") in ("length", "content_filter"):
                raise MultimodalResponseError("联合视觉返回被截断")
            parts = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, AttributeError):
            raise MultimodalResponseError("联合视觉响应结构不合法") from None
        if not isinstance(parts, list) or not parts:
            raise MultimodalResponseError("DashScope联合视觉返回必须是非空文本片段列表")
        texts: list[str] = []
        for part in parts:
            if not isinstance(part, dict) or set(part) != {"text"} or not isinstance(part["text"], str) or not part["text"].strip():
                raise MultimodalResponseError("DashScope联合视觉返回包含空或非文本片段")
            texts.append(part["text"])
        raw_usage=result.get('usage')
        # DashScope token names differ; keep only actually reported nonnegative integers.
        keys={'input_tokens':'prompt_tokens','output_tokens':'completion_tokens','total_tokens':'total_tokens'}
        usage={target:raw_usage[source] for source,target in keys.items()
            if type(raw_usage.get(source)) is int and raw_usage[source]>=0} if isinstance(raw_usage,dict) else None
        return TextCompletion(validate_multimodal_text(''.join(texts),json_object=json_object),usage or None,
            result.get('model'),choice.get('finish_reason'))

    def __init__(self):
        self.api_key = settings.AI_API_KEY
        self.base_url = settings.AI_API_BASE_URL or "https://dashscope.aliyuncs.com/api/v1"
        self.model = "qwen-vl-plus"

    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """调用通义千问 VL API"""
        try:
            with open(image_path, "rb") as f:
                image_b64 = base64.b64encode(f.read()).decode("utf-8")
            media_type = mimetypes.guess_type(image_path)[0] or "image/jpeg"

            async with httpx.AsyncClient(timeout=float(settings.AI_REQUEST_TIMEOUT_SECONDS), follow_redirects=False, trust_env=False) as client:
                response = await client.post(
                    f"{self.base_url}/services/aigc/multimodal-generation/generation",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "input": {
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {"image": f"data:{media_type};base64,{image_b64}"},
                                        {"text": build_prompt(metadata, lang="zh")},
                                    ],
                                }
                            ]
                        },
                    },
                )
                response.raise_for_status()
                result = response.json()

            content = result["output"]["choices"][0]["message"]["content"]
            elements = self._parse_response(content)
            elements.source = "ai"
            elements.ai_provider = self.get_provider_name()
            elements.confidence = None  # 模型未返回置信度：不编造数字，前端显示「未评估」
            return elements

        except Exception as e:
            logger.error("通义千问 VL 识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析千问 VL 返回内容 —— 共用实现，与其余供应商同一份口径。

        解析失败会抛 RecognitionParseError（由上层记为失败任务）；
        **不再返回空结果**：那等于把"没解析出来"伪装成"识别成功但什么都没看到"。
        """
        return parse_elements_json(content)

    def get_provider_name(self) -> str:
        return "qwen-vl"

    def is_available(self) -> bool:
        return bool(self.api_key)
