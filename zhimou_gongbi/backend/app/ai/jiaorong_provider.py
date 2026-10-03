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

from app.ai.base_provider import RecognitionElements, parse_elements_json
from app.ai.openai_provider import OpenAIProvider
from app.ai.prompts import build_prompt
from app.config import settings

logger = logging.getLogger(__name__)

# 交融官方要求：python 直连必须带 UA，否则被安全规则 403 拦截
JIAORONG_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
)

# 默认多模态模型（可用 AI_MODEL 环境变量覆盖）
JIAORONG_DEFAULT_MODEL = "jiaorong-qwen3-vl-32b-instruct"

# 提示词统一在 app/ai/prompts.py 构建（唯一事实源），本模块不再内嵌副本


class JiaorongProvider(OpenAIProvider):
    """交融 API：复用兼容多图协议，保留交融模型、端点与请求头。

    complete_multimodal沿用有界原件读取、ID配对与严格响应检查；
    经本类text_headers发送UA。模型不支持时仍明确失败，不换模型。
    """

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

            # 提示词由 app/ai/prompts.py 统一构建（含元数据增强），各供应商不再内嵌
            prompt = build_prompt(metadata, lang="zh")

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
            elements.confidence = None  # 模型未返回置信度：不编造数字，前端显示「未评估」
            return elements

        except Exception as e:
            logger.error("交融大模型识别失败: %s", e)
            raise

    def _parse_response(self, content: str) -> RecognitionElements:
        """解析交融返回内容 —— 共用实现，与其余供应商同一份口径。

        解析失败抛 RecognitionParseError（上层记为失败任务），不返回空结果冒充成功。
        """
        return parse_elements_json(content)

    def get_provider_name(self) -> str:
        return "jiaorong"

    def is_available(self) -> bool:
        return bool(self.api_key)

    def text_headers(self) -> Dict[str, str]:
        """文本补全同样必须带 UA：交融安全规则会 403 拦截无 UA 的 python 请求。"""
        headers = super().text_headers()
        headers["User-Agent"] = JIAORONG_USER_AGENT
        return headers
