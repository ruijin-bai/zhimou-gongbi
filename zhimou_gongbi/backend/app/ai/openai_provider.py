"""OpenAI GPT-4o 多模态识别 Provider"""
import base64
import logging
import mimetypes
from typing import Any, Dict

import httpx

from app.ai.base_provider import AIRecognitionProvider, RecognitionElements
from app.config import settings

logger = logging.getLogger(__name__)

GPT4O_PROMPT = """You are a construction log analyst. Analyze this construction photo and identify 6 types of construction elements. Return as JSON:
{"construction_part":"...","process":"...","personnel":"...","machinery":"...","materials":"...","completion_status":"...","issues":"..."}
"""


class OpenAIProvider(AIRecognitionProvider):
    """OpenAI GPT-4o API 实现"""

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

            async with httpx.AsyncClient(timeout=60.0, follow_redirects=False, trust_env=False) as client:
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
                                    {"type": "text", "text": GPT4O_PROMPT},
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
            elements.confidence = 0.95
            return elements

        except Exception as e:
            logger.error("GPT-4o 识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析返回"""
        import json
        try:
            start = content.find("{")
            end = content.rfind("}") + 1
            if start >= 0 and end > start:
                data = json.loads(content[start:end])
                return RecognitionElements(
                    construction_part=data.get("construction_part"),
                    process=data.get("process"),
                    personnel=data.get("personnel"),
                    machinery=data.get("machinery"),
                    materials=data.get("materials"),
                    completion_status=data.get("completion_status"),
                    issues=data.get("issues"),
                    original_elements=data,
                )
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("GPT-4o返回解析失败: %s", e)
        return RecognitionElements()

    def get_provider_name(self) -> str:
        return "gpt-4o"

    def is_available(self) -> bool:
        return bool(self.api_key)
