"""通义千问 VL 多模态识别 Provider"""
import base64
import logging
import mimetypes
from typing import Any, Dict

import httpx

from app.ai.base_provider import AIRecognitionProvider, RecognitionElements
from app.config import settings

logger = logging.getLogger(__name__)

QWEN_VL_PROMPT = """请分析这张施工照片，识别6类施工要素并以JSON返回：
{"construction_part":"施工部位","process":"工序内容","personnel":"人员投入","machinery":"机械投入","materials":"材料使用","completion_status":"完成状态","issues":"现场问题"}
"""


class QwenVLProvider(AIRecognitionProvider):
    """通义千问 VL API 实现"""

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

            async with httpx.AsyncClient(timeout=60.0, follow_redirects=False, trust_env=False) as client:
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
                                        {"text": QWEN_VL_PROMPT},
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
            elements.confidence = 0.90
            return elements

        except Exception as e:
            logger.error("通义千问 VL 识别失败: %s", e)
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
            logger.warning("千问VL返回解析失败: %s", e)
        return RecognitionElements()

    def get_provider_name(self) -> str:
        return "qwen-vl"

    def is_available(self) -> bool:
        return bool(self.api_key)
