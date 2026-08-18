"""交融大模型多模态识别 Provider（MaaS，OpenAI 兼容接口）

对接文档：https://c4ai.ccccltd.cn/open-doc/article/btpuere8/
- base_url：https://c4ai.ccccltd.cn/api/compatible/v1
- 鉴权：Authorization: Bearer {apikey}
- 注意：python 直连会被集团安全规则 403 拦截，必须带 User-Agent 请求头
- 多模态模型（拣选）：jiaorong-qwen3-vl-32b-instruct / jiaorong-glm-4.6v 等
"""
import base64
import logging
import mimetypes
from typing import Any, Dict

import httpx

from app.ai.base_provider import AIRecognitionProvider, RecognitionElements
from app.config import settings

logger = logging.getLogger(__name__)

# 交融官方要求：python 直连必须带 UA，否则被安全规则 403 拦截
JIAORONG_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
)

# 默认多模态模型（可用 AI_MODEL 环境变量覆盖）
JIAORONG_DEFAULT_MODEL = "jiaorong-qwen3-vl-32b-instruct"

JIAORONG_PROMPT = """你是一位专业的施工日志分析师。请分析这张施工照片，识别以下7类施工要素：
1. construction_part（施工部位）：照片中施工的具体部位或位置
2. process（工序内容）：正在进行的施工工序
3. personnel（人员投入）：现场施工人员数量及分工
4. machinery（机械投入）：使用的施工机械设备
5. materials（材料使用）：使用的施工材料及数量
6. completion_status（完成状态）：当前施工完成情况
7. issues（现场问题）：是否存在安全/质量问题，无则填"无"

请严格以 JSON 格式返回，不要输出多余内容：
{"construction_part":"...","process":"...","personnel":"...","machinery":"...","materials":"...","completion_status":"...","issues":"..."}
"""


class JiaorongProvider(AIRecognitionProvider):
    """交融大模型 API 实现（OpenAI 兼容）"""

    def __init__(self):
        # 交融文档指定 key 环境变量 ZHIMOU_AI_API_KEY；兼容回退到通用 AI_API_KEY
        self.api_key = settings.ZHIMOU_AI_API_KEY or settings.AI_API_KEY
        self.base_url = settings.AI_API_BASE_URL or "https://c4ai.ccccltd.cn/api/compatible/v1"
        self.model = settings.AI_MODEL or JIAORONG_DEFAULT_MODEL

    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """调用交融大模型 API（OpenAI 兼容 /chat/completions）"""
        try:
            with open(image_path, "rb") as f:
                image_b64 = base64.b64encode(f.read()).decode("utf-8")
            media_type = mimetypes.guess_type(image_path)[0] or "image/jpeg"

            # 构建 prompt（结合元数据增强识别准确度）
            prompt = JIAORONG_PROMPT
            if metadata.get("workpoint_name"):
                prompt += f"\n分部分项信息：{metadata['workpoint_name']}"
            if metadata.get("part_name"):
                prompt += f"\n施工部位：{metadata['part_name']}"
            if metadata.get("capture_method"):
                prompt += f"\n采集方式：{metadata['capture_method']}"

            # 不继承进程环境中的代理变量。该变量在当前环境会阻断交融直连；
            # 如需企业代理，应在系统配置中显式提供，而非由运行环境隐式注入。
            timeout = httpx.Timeout(
                timeout=float(settings.AI_REQUEST_TIMEOUT_SECONDS),
                connect=20.0,
                write=60.0,
                pool=20.0,
            )
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                        # 关键：交融会拦截一般 python 脚本请求，必须带 UA
                        "User-Agent": JIAORONG_USER_AGENT,
                    },
                    json={
                        "model": self.model,
                        # 施工日志仅需结构化要素；限制输出可显著降低视觉模型的无关推理时延。
                        "temperature": 0.1,
                        "max_tokens": 800,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": f"data:{media_type};base64,{image_b64}"
                                        },
                                    },
                                ],
                            }
                        ],
                    },
                )
                response.raise_for_status()
                result = response.json()

            content = result["choices"][0]["message"]["content"]
            elements = self._parse_response(content)
            elements.source = "ai"
            elements.ai_provider = self.get_provider_name()
            elements.confidence = 0.90
            return elements

        except Exception as e:
            logger.error("交融大模型识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析返回（提取 JSON）"""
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
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.warning("交融返回解析失败: %s", e)
        return RecognitionElements()

    def get_provider_name(self) -> str:
        return "jiaorong"

    def is_available(self) -> bool:
        return bool(self.api_key)
