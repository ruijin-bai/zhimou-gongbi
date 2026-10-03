"""识别提示词 —— 全供应商唯一事实源

## 为什么集中管理

此前 4 个供应商（交融/GLM/OpenAI/Qwen）各自内嵌一份提示词，已经漂移成 4 个版本：
有的写"识别 6 类"却列了 7 项，有的只给 JSON 骨架不给字段含义。
提示词是识别质量的**唯一源头**，一处定义才能保证换模型不换口径。
新增供应商必须引用本模块，不得再内嵌。

## 信任三要素（对应「AI 结果能不能被采信」）

1. **理由（rationale）**：要求模型说明判断依据，且**只能引用画面可见信息**。
   没有理由的结论无法被现场人员复核，等于黑箱。
2. **引用影像（citation）**：由 `source_image` 字段承载——识别是逐张影像做的，
   多图合成日报草稿时，每个字段要能回答"这句话是哪张图看出来的"。
3. **置信度**：本模块**明确禁止模型输出置信度数字**。
   大模型自报的置信度未经校准（calibration），报出来只会给人虚假的确定感；
   系统宁可如实显示「未评估」，也不编造百分比误导现场判断。

## 边界

模型只做"起草"，不代替人。提示词要求对看不清的内容填「无法判断」，
而不是猜一个像样的答案 —— 猜错会被现场当成事实沿用。
"""
from typing import Any, Dict

# 识别字段（键名 → 中文说明），顺序即提示词顺序
FIELD_SPECS = (
    ("construction_part", "施工部位：照片中施工的具体部位或位置"),
    ("process", "工序内容：正在进行的施工工序"),
    ("personnel", "人员投入：画面中可见的施工人员数量及分工"),
    ("machinery", "机械投入：画面中可见的施工机械设备"),
    ("materials", "材料使用：画面中可见的施工材料及数量"),
    ("completion_status", "完成状态：画面可判断的施工进展（不足以判断时填「无法判断」）"),
    ("issues", "现场问题：可见的安全/质量问题，无则填「无」"),
)

FIELD_SPECS_EN = (
    ("construction_part", "construction_part: the specific part or location under construction"),
    ("process", "process: the construction activity in progress"),
    ("personnel", "personnel: number and division of labour of workers visible in the photo"),
    ("machinery", "machinery: construction machinery visible in the photo"),
    ("materials", "materials: construction materials and quantities visible in the photo"),
    ("completion_status", "completion_status: progress inferable from the photo (use \"unknown\" if not determinable)"),
    ("issues", "issues: visible safety/quality problems, or \"none\""),
)

FIELD_KEYS = tuple(key for key, _ in FIELD_SPECS)

# 提示词版本 —— 评测结果必须能归因到具体提示词修订，否则"准确率"无法比较。
# 改动本文件的字段清单/规则/格式时**必须同时提升此版本号**。
PROMPT_VERSION = "v2-20260917-信任三要素"


def prompt_version() -> str:
    """当前生效的提示词版本。

    允许运维用 `AI_PROMPT_VERSION` 显式指定（做提示词 A/B 对比时用），
    未指定则以本文件内的 `PROMPT_VERSION` 为准 —— 保证"改了提示词却忘了改版本号"
    不会发生（版本号与提示词在同一份文件里）。
    """
    try:
        from app.config import settings
        override = getattr(settings, "AI_PROMPT_VERSION", None)
    except Exception:  # noqa: BLE001 — 配置不可用时不影响识别主流程
        override = None
    if override and str(override).strip() and str(override).strip() != "v1":
        # 兼容历史默认值 v1：它对应重构前的内嵌提示词，与当前内容不符，不再沿用
        return str(override).strip()
    return PROMPT_VERSION

# 字段值的统一兜底：无法判断时用这个词，而不是编一个像样的答案
UNKNOWN_TOKEN = "无法判断"
UNKNOWN_TOKEN_EN = "unknown"

_RULES = """要求：
- 只描述画面中**确实可见**的内容，不要推测画面之外的情况；
- 看不清或无法判断的字段，直接填「{unknown}」，不要猜测；
- 不要输出置信度、概率或任何表示确定程度的数字；
- rationale（判断依据）用一到两句话说明你是**根据画面中的哪些可见特征**得出上述结论的；
  若多数字段无法判断，rationale 就如实说明照片不足以判断，不要编理由。
- 严格以 JSON 返回，不要输出多余文字或 Markdown 代码块。"""

_RULES_EN = """Rules:
- Describe only what is ACTUALLY VISIBLE in the photo; do not speculate beyond it.
- If a field cannot be determined, set it to "{unknown}" instead of guessing.
- Do NOT output any confidence score, probability, or numeric certainty.
- "rationale": one or two sentences stating WHICH VISIBLE FEATURES led to your conclusions.
  If the photo is insufficient, say so honestly instead of inventing a reason.
- Return strict JSON only, with no extra text or Markdown code fence."""


def build_prompt(metadata: Dict[str, Any] | None = None, lang: str = "zh") -> str:
    """构建识别提示词。

    Args:
        metadata: 影像元数据（分项名称/部位/采集方式），用于增强识别准确度。
        lang: "zh"（默认，国内模型）或 "en"（OpenAI 等英文模型）。
    """
    metadata = metadata or {}
    if lang == "en":
        lines = "\n".join(f"{i}. {text}" for i, (_, text) in enumerate(FIELD_SPECS_EN, 1))
        head = (
            "You are a construction log analyst. Analyse this construction photo and "
            f"extract {len(FIELD_SPECS)} elements as JSON:\n{lines}\n"
        )
        rules = _RULES_EN.format(unknown=UNKNOWN_TOKEN_EN)
        schema = (
            "{\n"
            '  "construction_part": "...", "process": "...", "personnel": "...",\n'
            '  "machinery": "...", "materials": "...", "completion_status": "...",\n'
            '  "issues": "...",\n'
            '  "rationale": "which visible features support the above"\n'
            "}"
        )
    else:
        lines = "\n".join(f"{i}. {text}" for i, (_, text) in enumerate(FIELD_SPECS, 1))
        head = (
            "你是一位专业的施工日志分析师。请分析这张施工照片，"
            f"识别以下 {len(FIELD_SPECS)} 类施工要素：\n{lines}\n"
        )
        rules = _RULES.format(unknown=UNKNOWN_TOKEN)
        schema = (
            "{\n"
            '  "construction_part":"...", "process":"...", "personnel":"...",\n'
            '  "machinery":"...", "materials":"...", "completion_status":"...",\n'
            '  "issues":"...",\n'
            '  "rationale":"判断依据（依据画面的哪些可见特征）"\n'
            "}"
        )

    prompt = f"{head}\n{rules}\n\n返回格式：\n{schema}\n"

    # 已知上下文：帮助模型把画面与具体分项对应起来（不改变"只描述可见内容"的约束）
    context = []
    if metadata.get("workpoint_name"):
        context.append(("分项", metadata["workpoint_name"]) if lang == "zh" else ("Work item", metadata["workpoint_name"]))
    if metadata.get("part_name"):
        context.append(("施工部位", metadata["part_name"]) if lang == "zh" else ("Location", metadata["part_name"]))
    if metadata.get("capture_method"):
        context.append(("采集方式", metadata["capture_method"]) if lang == "zh" else ("Capture method", metadata["capture_method"]))
    if context:
        label = "补充上下文（仅供对照，仍以画面可见内容为准）" if lang == "zh" else \
            "Additional context (for reference only; the photo remains authoritative)"
        prompt += f"\n{label}：\n" + "\n".join(f"- {k}：{v}" for k, v in context) + "\n"
    return prompt


def unknown_tokens() -> tuple:
    """明确表示"**无法判断**"的写法（用于描述性字段：部位/工序/人员/机械/材料/完成状态）。

    ⚠️ 刻意不含 "None"/"null"/"-"：这些在 **issues（现场问题）** 字段里
    表示的是"**没有问题**"，不是"无法判断"。两类占位词混用会把
    「今日无安全问题」记成「无法判断」，甚至当成一条现场问题录进台账。
    问题字段的"无"请用 `no_issue_tokens()` 判定。
    """
    return (
        "无法判断", "无法确定", "不能判断", "无法识别", "无法评估",
        "unknown", "Unknown", "UNKNOWN", "unable to determine",
        "not determinable", "n/a", "N/A",
    )


# issues 字段表示"没有问题"的写法（中英混用场景必须都覆盖）
_NO_ISSUE_TOKENS = (
    "无", "无。", "无问题", "没有", "没有问题", "none", "None", "NONE",
    "no", "No", "no issues", "no problem", "no problems", "nil", "null",
    "-", "—", "N/A", "n/a",
)


def no_issue_tokens() -> tuple:
    """表示"现场无问题"的写法。"""
    return _NO_ISSUE_TOKENS


def is_no_issue(value) -> bool:
    """判断 issues 字段是否表示"没有问题"（空值也算没有）。"""
    if value is None:
        return True
    return str(value).strip() in _NO_ISSUE_TOKENS


def normalize_issue(value):
    """把 issues 字段归一为「无」或问题原文。

    英文模型返回 "none"、中文模型返回 "无"，语义相同，必须落成同一个值 ——
    否则「无」会被过滤掉、而 "none" 被当成一条真实问题推进问题台账。
    """
    if is_no_issue(value):
        return "无"
    return str(value).strip()
