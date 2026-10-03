"""来源种类（R13）—— 全系统唯一定义

设计规则 R13：演示、合成、真实采集、历史未知来源**全程可辨**；未知来源不能自动成为真实试点。

因此只允许四个值，并且**默认就是 legacy_unknown**：
- `real_capture`：有可判定证据表明是现场真实采集（真实上传通道 + 业务确认）；
- `demo`：随附的演示/种子数据；
- `synthetic`：合成或测试构造的数据；
- `legacy_unknown`：没有可判定证据。**不在演示清单里也不等于真实**。

注意两件容易搞错的事：
1. 只凭"某条记录不在演示清单交集里"**不能**判为 `real_capture`；那只说明"不是清单里那批"。
2. 这个字段表达的是**记录来源性质**，不是质量评价；`legacy_unknown` 不代表数据错，只代表来源没证据。
"""
from enum import Enum
from typing import Optional


class SourceKind(str, Enum):
    real_capture = "real_capture"
    demo = "demo"
    synthetic = "synthetic"
    legacy_unknown = "legacy_unknown"


SOURCE_KIND_LABELS = {
    SourceKind.real_capture.value: "真实现场采集",
    SourceKind.demo.value: "演示数据",
    SourceKind.synthetic.value: "合成/测试数据",
    SourceKind.legacy_unknown.value: "来源未知",
}

# 一句话解释，直接给前端展示：避免用户把"来源未知"读成"数据有问题"
SOURCE_KIND_HINTS = {
    SourceKind.real_capture.value: "有可判定证据表明来自现场真实采集",
    SourceKind.demo.value: "随附的演示/种子数据，不作为真实成效",
    SourceKind.synthetic.value: "合成或测试构造的数据，不作为真实成效",
    SourceKind.legacy_unknown.value: "缺少可判定来源证据；未核实，也不等于伪造",
}

ALLOWED_SOURCE_KINDS = tuple(kind.value for kind in SourceKind)

# 计入"真实成效"的来源（只有这一类）。其余一律不得用于真实试点/效益口径。
REAL_SOURCE_KINDS = (SourceKind.real_capture.value,)


def normalize_source_kind(value: Optional[str]) -> str:
    """把外部传入/历史脏值收敛到合法枚举。

    非法值一律降到 `legacy_unknown` 而不是抛错：读路径上不能因为一条脏数据
    让整个列表 500。写路径要校验的地方请显式用 `ALLOWED_SOURCE_KINDS`。
    """
    if value is None:
        return SourceKind.legacy_unknown.value
    candidate = str(value).strip()
    return candidate if candidate in ALLOWED_SOURCE_KINDS else SourceKind.legacy_unknown.value


def is_real_source(value: Optional[str]) -> bool:
    return normalize_source_kind(value) in REAL_SOURCE_KINDS


def source_kind_meta(value: Optional[str]) -> dict:
    """给前端用的展示元数据（值、标签、解释、是否计入真实成效）。"""
    normalized = normalize_source_kind(value)
    return {
        "value": normalized,
        "label": SOURCE_KIND_LABELS[normalized],
        "hint": SOURCE_KIND_HINTS[normalized],
        "counts_as_real": is_real_source(normalized),
    }
