"""智谱 GLM-4V 多模态识别 Provider"""
import base64
import logging
import mimetypes
from typing import Any, Dict

import httpx

from app.ai.base_provider import (
    AIRecognitionProvider, RecognitionElements, parse_elements_json,
)
from app.ai.prompts import build_prompt
from app.config import settings

logger = logging.getLogger(__name__)

# GLM-4V 识别 Prompt 模板
# 提示词统一在 app/ai/prompts.py 构建（唯一事实源），本模块不再内嵌副本


class GLM4VProvider(AIRecognitionProvider):
    """智谱 GLM-4V API 实现"""

    def __init__(self):
        self.api_key = settings.AI_API_KEY
        self.base_url = settings.AI_API_BASE_URL or "https://open.bigmodel.cn/api/paas/v4"
        self.model = "glm-4v"

    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """调用 GLM-4V API 识别"""
        try:
            # 读取图片并转 base64
            with open(image_path, "rb") as f:
                image_b64 = base64.b64encode(f.read()).decode("utf-8")
            media_type = mimetypes.guess_type(image_path)[0] or "image/jpeg"

            # 构建 prompt（结合元数据）
            prompt = build_prompt(metadata, lang="zh")
            if metadata.get("workpoint_name"):
                prompt += f"\n分项信息：{metadata['workpoint_name']}"
            if metadata.get("part_name"):
                prompt += f"\n施工部位：{metadata['part_name']}"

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
                                    {"type": "text", "text": prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": f"data:{media_type};base64,{image_b64}"},
                                    },
                                ],
                            }
                        ],
                    },
                )
                response.raise_for_status()
                result = response.json()

            # 解析返回
            content = result["choices"][0]["message"]["content"]
            elements = self._parse_response(content)
            elements.source = "ai"
            elements.ai_provider = self.get_provider_name()
            elements.confidence = None  # 模型未返回置信度：不编造数字，前端显示「未评估」
            return elements

        except Exception as e:
            logger.error("GLM-4V 识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析 GLM-4V 返回内容 —— 共用实现，与其余供应商同一份口径。

        解析失败会抛 RecognitionParseError（由上层记为失败任务）；
        **不再返回空结果**：那等于把"没解析出来"伪装成"识别成功但什么都没看到"。
        """
        return parse_elements_json(content)

    def get_provider_name(self) -> str:
        return "glm-4v"

    def is_available(self) -> bool:
        return bool(self.api_key)
