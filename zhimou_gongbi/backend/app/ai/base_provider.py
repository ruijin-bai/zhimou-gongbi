"""AIRecognitionProvider 抽象基类 — 统一多模态识别接口"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, TypedDict, NotRequired


class MultimodalImage(TypedDict):
    """已由服务层授权的本地影像；ID用于把模型引用对应回原始影像。"""
    path: str
    source_image_id: str
    expected_sha256: NotRequired[Optional[str]]


class UnsupportedMultimodalError(NotImplementedError):
    """供应商未实现单请求联合视觉；不能降级成逐张识别冒充联合推理。"""


class MultimodalInputError(ValueError):
    """联合视觉的本地输入不合法。错误信息不包含文件内容或绝对路径。"""


class MultimodalResponseError(ValueError):
    """供应商返回内容不符合联合视觉响应约定。"""


@dataclass(frozen=True)
class TextCompletion:
    content: str
    usage: Optional[Dict[str, int]] = None
    model: Optional[str] = None
    finish_reason: Optional[str] = None


# 产品自己的成本/内存边界，较供应商协议上限保守；不是模型能力声明。
MAX_JOINT_IMAGES = 16
MAX_JOINT_IMAGE_BYTES = 8 * 1024 * 1024
MAX_JOINT_TOTAL_BYTES = 32 * 1024 * 1024
MAX_JOINT_IMAGE_PIXELS = 25_000_000


def prepare_multimodal_images(images: list[MultimodalImage]) -> list[tuple[str, str]]:
    """一次有界读取，按实际字节验证并封装 data URL，不让模型读取外部URL。

    项目/账号权限及允许的图片根目录由调用服务层核定。这里只接受本地
    普通文件，不解析远程URL，也不猜测相邻文件；校验和请求共用同一份字节。
    """
    import base64
    import io
    import os
    import re
    import stat
    import warnings
    from pathlib import Path

    from PIL import Image, UnidentifiedImageError

    if not isinstance(images, list) or not 1 <= len(images) <= MAX_JOINT_IMAGES:
        raise MultimodalInputError("联合视觉需提供1至16张本地影像")
    prepared: list[tuple[str, str]] = []
    ids: set[str] = set()
    total = 0
    mime_types = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
    for item in images:
        if not isinstance(item, dict):
            raise MultimodalInputError("影像输入必须包含path与source_image_id")
        image_id = item.get("source_image_id")
        if not isinstance(image_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", image_id):
            raise MultimodalInputError("影像ID为空或格式不合法")
        if image_id in ids:
            raise MultimodalInputError("联合视觉影像ID不得重复")
        ids.add(image_id)
        path = item.get("path")
        if not isinstance(path, str) or not path or "\x00" in path:
            raise MultimodalInputError("影像路径必须是本地文件")
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", path) or path.lower().startswith("data:") or path.startswith(("\\\\", "//")):
            raise MultimodalInputError("联合视觉不接受远程影像地址")
        image_path = Path(path)
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            raise MultimodalInputError("联合视觉仅接受JPEG、PNG或WEBP图片")
        try:
            with image_path.open("rb") as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    raise MultimodalInputError("影像路径必须是本地普通文件")
                raw = source.read(MAX_JOINT_IMAGE_BYTES + 1)
        except OSError:
            raise MultimodalInputError("本地影像不可读取") from None
        if not raw or len(raw) > MAX_JOINT_IMAGE_BYTES:
            raise MultimodalInputError("单张影像为空或超过8MiB")
        if item.get('expected_sha256'):
            import hashlib
            if hashlib.sha256(raw).hexdigest() != item['expected_sha256']:
                raise MultimodalInputError("所选原件字节已变化，未发送模型")
        total += len(raw)
        if total > MAX_JOINT_TOTAL_BYTES:
            raise MultimodalInputError("联合视觉影像合计超过32MiB")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as image:
                    if image.format not in mime_types or getattr(image, "n_frames", 1) != 1:
                        raise MultimodalInputError("联合视觉仅接受非动画JPEG、PNG或WEBP图片")
                    if image.width * image.height > MAX_JOINT_IMAGE_PIXELS:
                        raise MultimodalInputError("单张影像像素过多")
                    mime_type = mime_types[image.format]
                    image.load()
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, ValueError) as exc:
            if isinstance(exc, MultimodalInputError):
                raise
            raise MultimodalInputError("影像字节不是可读的JPEG、PNG或WEBP图片") from None
        prepared.append((image_id, f"data:{mime_type};base64,{base64.b64encode(raw).decode('ascii')}"))
    return prepared


def validate_multimodal_arguments(prompt: str, system: Optional[str], max_tokens: int, temperature: float, json_object: bool) -> None:
    import math
    if not isinstance(prompt, str) or not prompt.strip():
        raise MultimodalInputError("联合视觉提示词不能为空")
    if system is not None and not isinstance(system, str):
        raise MultimodalInputError("联合视觉system必须是文本")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise MultimodalInputError("联合视觉max_tokens必须是正整数")
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or not 0 <= temperature < 2:
        raise MultimodalInputError("联合视觉temperature必须在[0,2)范围内")
    if not isinstance(json_object, bool):
        raise MultimodalInputError("联合视觉json_object必须是布尔值")


def validate_multimodal_text(content: Any, *, json_object: bool) -> str:
    import json
    if not isinstance(content, str) or not content.strip():
        raise MultimodalResponseError("联合视觉返回为空或不是文本")
    if json_object:
        try:
            def reject_non_json_number(value: str) -> None:
                raise ValueError("non-JSON numeric constant")
            parsed = json.loads(content, parse_constant=reject_non_json_number)
        except (ValueError, TypeError):
            raise MultimodalResponseError("联合视觉未返回完整JSON对象") from None
        if not isinstance(parsed, dict):
            raise MultimodalResponseError("联合视觉JSON返回必须是对象")
    return content


@dataclass
class RecognitionElements:
    """识别结果 — 6类施工要素"""
    construction_part: Optional[str] = None       # 施工部位
    process: Optional[str] = None                  # 工序内容
    personnel: Optional[str] = None                # 人员投入
    machinery: Optional[str] = None                # 机械投入
    materials: Optional[str] = None                # 材料使用
    completion_status: Optional[str] = None        # 完成状态
    issues: Optional[str] = None                   # 现场问题
    confidence: Optional[float] = None             # 置信度(0-1)；None=模型未给出，不编造数字
    source: str = "ai"                             # 来源: ai / rule_engine
    ai_provider: Optional[str] = None              # AI供应商名称
    original_elements: Optional[Dict[str, Any]] = field(default_factory=dict)  # 原始结果
    is_demo: bool = False              # 是否 DEMO 模式产出（诚实标注，非真实 AI）
    needs_review: bool = False         # 模型输出关键字段缺失/异常，标记待人工复核（LLM 信任边界）
    # 判断依据：模型说明"根据画面中的哪些可见特征"得出结论。
    # 没有理由的结论无法被现场复核，等于黑箱 —— 这是 AI 结果可被采信的前提之一。
    rationale: Optional[str] = None
    # 本条结论所依据的影像（识别为逐张进行；多图合成草稿时用于逐字段溯源）
    source_image_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """转为字典"""
        return {
            "construction_part": self.construction_part,
            "process": self.process,
            "personnel": self.personnel,
            "machinery": self.machinery,
            "materials": self.materials,
            "completion_status": self.completion_status,
            "issues": self.issues,
            "confidence": self.confidence,
            "source": self.source,
            "ai_provider": self.ai_provider,
            "original_elements": self.original_elements,
            "is_demo": self.is_demo,
            "needs_review": self.needs_review,
            "rationale": self.rationale,
            "source_image_id": self.source_image_id,
        }


def parse_rationale(data: Dict[str, Any]) -> Optional[str]:
    """从模型返回的 JSON 中取出"判断依据"。

    不同模型对同一要求的键名写法不一（rationale / reason / basis / 判断依据），
    这里统一归一，避免每个供应商各写一套、遗漏一种写法就静默丢失理由。
    取不到就返回 None（**不编造理由**）—— 前端会显示「模型未给出判断依据」。
    """
    for key in ("rationale", "reason", "reasoning", "basis", "explanation", "判断依据", "理由"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        # 少数模型返回列表（逐条依据）
        if isinstance(value, (list, tuple)):
            parts = [str(v).strip() for v in value if str(v).strip()]
            if parts:
                return "；".join(parts)
    return None


def normalize_unknown(value: Optional[str]) -> Optional[str]:
    """把各种"无法判断"写法归一为空串之外的中文统一表述，便于前端一致展示。

    返回 None 表示该字段确实没有可展示内容（保持原样为空）。
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    from app.ai.prompts import unknown_tokens
    if text in unknown_tokens():
        return "无法判断"
    return text


def parse_elements_json(content: str) -> RecognitionElements:
    """从模型返回文本中提取 JSON 并解析为识别要素（全供应商共用）。

    此前 4 个 provider 各写一份完全相同的解析（找首尾花括号 → json.loads → 逐字段取值），
    任何一处补字段都会漏掉另外三处。集中一份，新增字段只改这里。

    **解析失败抛 `RecognitionParseError`，不再返回空结果**：返回空结果等于
    把"模型输出没解析出来"伪装成"识别成功但什么都没看到"——
    既骗了现场，也污染评测集（把格式失败算成模型能力不足）。
    """
    import json as _json

    from app.ai.json_guard import RecognitionParseError, coerce_fields, extract_json_object
    from app.ai.prompts import FIELD_KEYS

    try:
        data, repair = extract_json_object(content)
    except RecognitionParseError:
        raise
    data = coerce_fields(data, FIELD_KEYS)
    if repair != "as_is":
        # 修复手法要留痕：频繁出现说明该换更严格的输出约束或换模型
        import logging
        logging.getLogger(__name__).warning(
            "模型输出非严格 JSON，已用修复手法 %s 解析（原文长度 %s）", repair, len(content or "")
        )
    from app.ai.prompts import normalize_issue
    return RecognitionElements(
        construction_part=normalize_unknown(data.get("construction_part")),
        process=normalize_unknown(data.get("process")),
        personnel=normalize_unknown(data.get("personnel")),
        machinery=normalize_unknown(data.get("machinery")),
        materials=normalize_unknown(data.get("materials")),
        completion_status=normalize_unknown(data.get("completion_status")),
        # issues 走"无问题"归一：英文 none / 中文 无 必须落成同一个值
        issues=normalize_issue(data.get("issues")),
        rationale=parse_rationale(data),
        original_elements=data,
    )


class AIRecognitionProvider(ABC):
    """AI 识别供应商抽象基类"""
    supports_joint_images = False

    async def complete_multimodal(
        self,
        images: list[MultimodalImage],
        prompt: str,
        system: Optional[str] = None,
        *,
        max_tokens: int = 1500,
        temperature: float = 0.3,
        json_object: bool = True,
    ) -> str:
        """同一模型请求处理多张原始图片；缺能力明确失败，不逐张降级。"""
        raise UnsupportedMultimodalError("当前供应商不支持单请求多图联合视觉")

    async def complete_multimodal_result(self, images, prompt, system=None, **kwargs) -> TextCompletion:
        """Older adapters have no usage; preserve that unknown rather than inventing zero."""
        return TextCompletion(await self.complete_multimodal(images, prompt, system, **kwargs), None, self.model, None)

    @abstractmethod
    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """识别 6 类施工要素

        Args:
            image_path: 图片文件路径
            metadata: 影像元数据（分项/部位/采集方式等）

        Returns:
            RecognitionElements: 识别结果
        """
        ...

    @abstractmethod
    def get_provider_name(self) -> str:
        """获取供应商名称"""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """检查是否可用（API Key 是否配置）"""
        ...

    # ===== 纯文本能力（周月报综述/风险提示等文字归纳） =====

    def text_endpoint(self) -> str:
        """文本补全端点。默认按 OpenAI 兼容 /chat/completions 约定。"""
        return f"{self.base_url}/chat/completions"

    def text_headers(self) -> Dict[str, str]:
        """文本补全请求头；子类可追加自家要求（如交融必须带 UA）。"""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def complete_text(
        self,
        prompt: str,
        system: Optional[str] = None,
        *,
        max_tokens: int = 1500,
        temperature: float = 0.3,
        json_object: bool = True,
    ) -> str:
        result = await self.complete_text_result(prompt, system, max_tokens=max_tokens,
            temperature=temperature, json_object=json_object)
        return result.content

    async def complete_text_result(
        self, prompt: str, system: Optional[str] = None, *, max_tokens: int = 1500,
        temperature: float = 0.3, json_object: bool = True,
    ) -> TextCompletion:
        """纯文本补全（不传图片）。

        与视觉识别走同一套供应商配置（base_url/key/model），失败即抛错，
        不做任何本地模板降级 —— 报表里的「AI 综述」必须是模型写的。
        """
        import httpx
        from app.config import settings

        messages: list = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if json_object:
            payload["response_format"] = {"type": "json_object"}

        # trust_env=False：不继承进程代理变量（会阻断内网直连）
        timeout = httpx.Timeout(
            timeout=float(settings.AI_REQUEST_TIMEOUT_SECONDS),
            connect=20.0,
            write=60.0,
            pool=20.0,
        )
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = await client.post(self.text_endpoint(), headers=self.text_headers(), json=payload)
            response.raise_for_status()
            result = response.json()
        choice = result["choices"][0]
        content = choice["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("文本供应商返回格式错误")
        raw_usage = result.get("usage")
        usage = None
        if isinstance(raw_usage, dict):
            values = {key: raw_usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                if type(raw_usage.get(key)) is int and raw_usage[key] >= 0}
            usage = values or None
        return TextCompletion(content, usage, result.get("model"), choice.get("finish_reason"))
