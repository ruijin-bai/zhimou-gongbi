"""智谱 GLM-4V 多模态识别 Provider"""
import base64
import logging
import mimetypes
from typing import Any, Dict

import httpx

from app.ai.base_provider import AIRecognitionProvider, RecognitionElements
from app.config import settings

logger = logging.getLogger(__name__)

# GLM-4V 识别 Prompt 模板
GLM4V_PROMPT = """你是一位专业的施工日志分析师。请分析这张施工照片，识别以下6类施工要素：
1. 施工部位：照片中施工的具体部位或位置
2. 工序内容：正在进行的施工工序
3. 人员投入：现场施工人员数量及分工
4. 机械投入：使用的施工机械设备
5. 材料使用：使用的施工材料及数量
6. 完成状态：当前施工完成情况
7. 现场问题：是否存在安全/质量问题

请以JSON格式返回结果：
{"construction_part":"...","process":"...","personnel":"...","machinery":"...","materials":"...","completion_status":"...","issues":"..."}
"""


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
            prompt = GLM4V_PROMPT
            if metadata.get("workpoint_name"):
                prompt += f"\n分部分项信息：{metadata['workpoint_name']}"
            if metadata.get("part_name"):
                prompt += f"\n施工部位：{metadata['part_name']}"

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
            elements.confidence = 0.92  # GLM-4V 默认置信度
            return elements

        except Exception as e:
            logger.error("GLM-4V 识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析 GLM-4V 返回的 JSON 文本"""
        import json
        try:
            # 尝试提取 JSON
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
            logger.warning("GLM-4V 返回解析失败: %s", e)

        return RecognitionElements()

    def get_provider_name(self) -> str:
        return "glm-4v"

    def is_available(self) -> bool:
        return bool(self.api_key)
