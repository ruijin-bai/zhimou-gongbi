"""T12 评测数据协议 —— 划分冻结、重复图隔离、来源可辨

## 三个必须解决的评测作弊/失真路径

1. **复制图跨划分**：同一张照片（或同一张照片的复制）分别放进训练与测试，
   测试成绩反映的是"背过这张图"，不是识别能力。按图内容 hash 分组，整组进同一划分。
2. **划分漂移**：每次跑评测重新随机划分，指标就不可比。划分必须**冻结**并可复现：
   用 `seed + sample_id` 的稳定哈希做分桶，同一样本永远落同一划分。
3. **来源混杂**：demo / 规则引擎产出、以及引用了已失联记录的旧快照混进来，
   会得出既不是"模型能力"也不是"真实成效"的数字。来源必须显式，未知就是未知。

另外：**样本量不足时报告必须说不足**，不得用合成数据补齐后宣布达标。
"""
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

SPLIT_TRAIN = "train"
SPLIT_VALIDATION = "validation"
SPLIT_TEST = "test"
SPLITS = (SPLIT_TRAIN, SPLIT_VALIDATION, SPLIT_TEST)

# 每个划分的目标占比（合计 1.0）
DEFAULT_RATIOS = {SPLIT_TRAIN: 0.6, SPLIT_VALIDATION: 0.2, SPLIT_TEST: 0.2}

# 可参与评分的来源：只有真实 AI 产出。其余一律排除，且报告里要说明排除了什么
SCORABLE_SOURCES = ("ai",)


@dataclass
class DatasetIssue:
    """一条数据协议问题（不阻断加载，但必须出现在报告里）。"""

    kind: str
    detail: str
    sample_ids: List[str] = field(default_factory=list)


def stable_bucket(key: str, seed: str) -> float:
    """把任意字符串稳定映射到 [0,1)：同 key + 同 seed 永远同值（划分可复现）。"""
    digest = hashlib.sha256(f"{seed}::{key}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / float(0xFFFFFFFF)


def assign_split(sample_id: str, seed: str, ratios: Optional[Dict[str, float]] = None) -> str:
    """按稳定哈希分配划分。样本量小时也能保证可复现，不做随机打乱。"""
    ratios = ratios or DEFAULT_RATIOS
    bucket = stable_bucket(sample_id, seed)
    cumulative = 0.0
    for split in SPLITS:
        cumulative += ratios.get(split, 0.0)
        if bucket < cumulative:
            return split
    return SPLITS[-1]


def group_key(sample: dict) -> str:
    """样本的分组键：**同一张图（或其复制）必须同组**。

    优先用图片内容 hash；缺失时退回 image_id；再缺退回 daily_log_id。
    全都缺失才用样本自身的 id —— 这时无法防泄漏，会在问题清单里显式记一条。
    """
    provenance = sample.get("provenance") or {}
    image_hash = provenance.get("image_sha256") or sample.get("image_sha256")
    if image_hash:
        return f"hash:{str(image_hash).strip().lower()}"
    if sample.get("image_id"):
        return f"img:{sample['image_id']}"
    if provenance.get("daily_log_id") or sample.get("daily_log_id"):
        return f"log:{provenance.get('daily_log_id') or sample.get('daily_log_id')}"
    return f"self:{sample.get('sample_id') or sample.get('id') or 'unknown'}"


def freeze_splits(samples: Sequence[dict], seed: str = "t12-v1") -> dict:
    """冻结划分：同组样本进同一划分；输出可存盘复用（不重新随机会话）。

    返回 `{sample_id: split}` 与统计。**组内样本量差异大时仍按组分配**，
    所以最终划分占比可能与目标略有偏差 —— 这是防止泄漏必须付出的代价，报告里如实说明。
    """
    groups: Dict[str, List[str]] = defaultdict(list)
    for index, sample in enumerate(samples):
        sample_id = str(sample.get("sample_id") or sample.get("id") or f"idx-{index}")
        groups[group_key(sample)].append(sample_id)

    mapping: Dict[str, str] = {}
    group_split: Dict[str, str] = {}
    for key, members in groups.items():
        split = assign_split(key, seed)
        group_split[key] = split
        for member in members:
            mapping[member] = split

    counts = {split: 0 for split in SPLITS}
    for split in mapping.values():
        counts[split] += 1
    return {
        "seed": seed,
        "ratios": dict(DEFAULT_RATIOS),
        "splits": mapping,
        "group_of": {member: key for key, members in groups.items() for member in members},
        "counts": counts,
        "group_count": len(groups),
        "note": "按图内容 hash 分组后整组分配，因此各划分实际占比可能与目标有偏差。",
    }


def detect_leaks(samples: Sequence[dict], mapping: Dict[str, str]) -> List[DatasetIssue]:
    """检查同一组是否跨划分（跨了就是泄漏，必须报出来）。"""
    seen: Dict[str, set] = defaultdict(set)
    members: Dict[str, List[str]] = defaultdict(list)
    for index, sample in enumerate(samples):
        sample_id = str(sample.get("sample_id") or sample.get("id") or f"idx-{index}")
        split = mapping.get(sample_id)
        if split is None:
            continue
        key = group_key(sample)
        seen[key].add(split)
        members[key].append(sample_id)
    issues: List[DatasetIssue] = []
    for key, splits in seen.items():
        if len(splits) > 1:
            issues.append(DatasetIssue(
                kind="split_leak",
                detail=f"同一图组 {key} 出现在多个划分 {sorted(splits)}",
                sample_ids=sorted(members[key]),
            ))
    return issues


def detect_duplicate_groups(samples: Sequence[dict]) -> List[DatasetIssue]:
    """检出重复图组（同一张图的多条样本）：用于显式说明"去重后样本量是多少"。"""
    groups: Dict[str, List[str]] = defaultdict(list)
    for index, sample in enumerate(samples):
        sample_id = str(sample.get("sample_id") or sample.get("id") or f"idx-{index}")
        groups[group_key(sample)].append(sample_id)
    return [
        DatasetIssue(kind="duplicate_group", detail=f"图组 {key} 有 {len(ids)} 条样本", sample_ids=sorted(ids))
        for key, ids in groups.items() if len(ids) > 1
    ]


def classify_sources(samples: Sequence[dict]) -> dict:
    """来源清点：可评分 / 不可评分 各自多少、为什么。

    "不在演示清单里"**不等于**真实来源；`recognition_source` 缺失即记为 unknown。
    """
    counts: Dict[str, int] = defaultdict(int)
    for sample in samples:
        provenance = sample.get("provenance") or {}
        source = provenance.get("recognition_source") or sample.get("recognition_source")
        counts[str(source) if source else "unknown"] += 1
    scorable = sum(count for source, count in counts.items() if source in SCORABLE_SOURCES)
    return {
        "by_source": dict(sorted(counts.items())),
        "scorable": scorable,
        "excluded": len(samples) - scorable,
        "scorable_sources": list(SCORABLE_SOURCES),
        "note": "只有 recognition_source=ai 的样本参与评分；缺失来源按 unknown 处理，不按真实计算。",
    }


def detect_orphan_references(samples: Sequence[dict], known_ids: Optional[Iterable[str]] = None) -> List[DatasetIssue]:
    """检出引用了「当前库中已不存在」的记录的样本（T06 审计发现旧快照全部失联）。

    这类样本不能当真实标签集：既不是当前演示集，也不是当前真实集，状态是"失联未定"。
    `known_ids` 为 None 时只做"是否声明了来源 id"的检查。
    """
    known = set(str(item) for item in known_ids) if known_ids is not None else None
    issues: List[DatasetIssue] = []
    for index, sample in enumerate(samples):
        sample_id = str(sample.get("sample_id") or sample.get("id") or f"idx-{index}")
        provenance = sample.get("provenance") or {}
        log_id = provenance.get("daily_log_id") or sample.get("daily_log_id")
        image_id = sample.get("image_id") or provenance.get("image_id")
        if not log_id and not image_id:
            issues.append(DatasetIssue(
                kind="missing_provenance",
                detail="样本既没有日报 id 也没有影像 id，无法回溯到原始记录",
                sample_ids=[sample_id],
            ))
            continue
        if known is None:
            # 没有传入"当前库里有哪些记录"时，只能证明样本**声称引用了**来源，
            # 不能证明该来源仍然存在 —— 调用方要判断是否失联必须传 known_ids。
            continue
        # 只要**任一**引用到的记录仍在库中，就不算失联
        refs = [str(ref) for ref in (log_id, image_id) if ref]
        if refs and any(ref in known for ref in refs):
            continue
        issues.append(DatasetIssue(
            kind="orphan_reference",
            detail=f"引用的记录在当前库中不存在：{refs}",
            sample_ids=[sample_id],
        ))
    return issues


def dataset_summary(
    samples: Sequence[dict],
    mapping: Optional[Dict[str, str]] = None,
    known_ids: Optional[Iterable[str]] = None,
) -> dict:
    """数据集协议体检：来源、重复、泄漏、失联引用，一次给全。

    `known_ids`：当前库中确实存在的日报/影像 id 集合。**不传就按"什么都不知道"处理**——
    所有声明了来源 id 的样本都会被标为失联，因为此处无法证明它们还存在。
    要用真实库核对，请显式传入（T06 审计发现旧快照引用的记录全部失联）。
    """
    sources = classify_sources(samples)
    duplicates = detect_duplicate_groups(samples)
    leaks = detect_leaks(samples, mapping) if mapping else []
    orphans = detect_orphan_references(samples, known_ids if known_ids is not None else set())
    unique_groups = len({group_key(sample) for sample in samples})
    return {
        "samples": len(samples),
        "unique_image_groups": unique_groups,
        "duplicate_groups": len(duplicates),
        "sources": sources,
        "issues": {
            "split_leak": [issue.detail for issue in leaks],
            "duplicate_group": [issue.detail for issue in duplicates],
            "orphan_reference": [issue.detail for issue in orphans if issue.kind == "orphan_reference"],
            "missing_provenance": [issue.detail for issue in orphans if issue.kind == "missing_provenance"],
        },
        "verdict": _verdict(sources, leaks, orphans),
    }


def _verdict(sources: dict, leaks: List[DatasetIssue], orphans: List[DatasetIssue]) -> dict:
    """数据集能否支撑"真实准确率"结论 —— 明确说能/不能以及为什么。"""
    blockers: List[str] = []
    if sources["scorable"] == 0:
        blockers.append("没有可评分的真实 AI 样本，不构成任何准确率结论")
    if leaks:
        blockers.append(f"存在 {len(leaks)} 处跨划分重复图组，测试成绩不可信")
    orphan_count = len([issue for issue in orphans if issue.kind == "orphan_reference"])
    if orphan_count:
        blockers.append(f"{orphan_count} 条样本引用的原始记录已不在库中（失联未定），不能纳入真实标签集")
    return {
        "can_claim_real_accuracy": not blockers,
        "blockers": blockers,
        "note": "样本量不足时只能报告不足，不得用合成数据补齐后宣布达标。",
    }


def save_splits(path, payload: dict) -> None:
    """划分存盘：之后所有评测必须读同一个文件，不得重新随机。"""
    from pathlib import Path

    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_splits(path) -> dict:
    from pathlib import Path

    return json.loads(Path(path).read_text(encoding="utf-8"))


# 正式快照独立于旧弱标注/宽松协议。此处只验证显式本地 JSON 声明，
# 不连接业务库、不读取照片、不替外部执行或标签真实性作认证。
FORMAL_PROTOCOL = "formal_v2"
FORMAL_METHODS = ("single_image", "evidence_check", "cross_record")


class FormalProtocolError(ValueError):
    pass


def canonical_sha256(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode("utf-8")).hexdigest()


def _hash(value, label):
    import re
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise FormalProtocolError(label + " 必须是小写 SHA256")
    return value


def formal_samples(samples, methods=FORMAL_METHODS):
    """样本、标签、三个上下文、完整影像输入和来源均须明确；不自动补 split。"""
    if len(methods) != 3 or len(set(methods)) != 3 or any(not isinstance(item, str) or not item.strip() for item in methods):
        raise FormalProtocolError("必须声明三个不同的 method_id")
    if not isinstance(samples, list) or not samples:
        raise FormalProtocolError("正式样本集必须是非空列表")
    sealed, identities, hash_splits, image_identity = [], set(), defaultdict(set), {}
    for sample in samples:
        if not isinstance(sample, dict):
            raise FormalProtocolError("每条样本必须是 JSON 对象")
        sample_id = sample.get("sample_id")
        if not isinstance(sample_id, str) or not sample_id.strip() or sample_id in identities:
            raise FormalProtocolError("sample_id 缺失或重复")
        identities.add(sample_id)
        if sample.get("split") not in SPLITS:
            raise FormalProtocolError(sample_id + " 缺少合法的固定 split")
        labels, contexts, provenance = sample.get("labels"), sample.get("contexts"), sample.get("provenance")
        if not isinstance(labels, dict) or not labels or any(not isinstance(k, str) or v is None
                or (isinstance(v, str) and not v.strip()) for k, v in labels.items()):
            raise FormalProtocolError(sample_id + " 缺少明确标签；无法判断须显式标注，不能用空值代替")
        if not isinstance(contexts, dict) or set(contexts) != set(methods) or any(not isinstance(v, dict) for v in contexts.values()):
            raise FormalProtocolError(sample_id + " 须冻结三个方法各自的上下文")
        if not isinstance(provenance, dict) or not provenance.get("source_kind") or not provenance.get("label_kind"):
            raise FormalProtocolError(sample_id + " 须声明业务来源性质与标签方式")
        images = sample.get("images")
        if not isinstance(images, list) or not images:
            raise FormalProtocolError(sample_id + " 缺少显式完整影像输入")
        seen_images = set()
        for image in images:
            image_id = image.get("image_id") if isinstance(image, dict) else None
            digest = _hash(image.get("sha256") if isinstance(image, dict) else None, sample_id + " 影像摘要")
            if not isinstance(image_id, str) or not image_id.strip() or image_id in seen_images:
                raise FormalProtocolError(sample_id + " 影像标识缺失或重复")
            seen_images.add(image_id)
            if image_id in image_identity and image_identity[image_id] != digest:
                raise FormalProtocolError("同一影像标识声明了不同内容")
            image_identity[image_id] = digest
            hash_splits[digest].add(sample["split"])
        for method, context in contexts.items():
            inputs = context.get("image_ids")
            if (not isinstance(inputs, list) or not inputs or any(not isinstance(item, str) for item in inputs)
                    or len(set(inputs)) != len(inputs) or not set(inputs).issubset(seen_images)):
                raise FormalProtocolError(sample_id + " 方法 " + method + " 的影像输入未完整声明于 images")
            if method == "single_image" and len(inputs) != 1:
                raise FormalProtocolError("single_image 基线必须是明确的一张图")
        # 原样封存整个显式样本（包括标签依据/范围），不是只封存 split 或 hash 字段。
        if "finding_labels" in sample:
            try:
                from .eval_findings import validate_labels
            except ImportError:
                from eval_findings import validate_labels
            try:
                validate_labels(sample, {key: canonical_sha256({"context": contexts[key],
                    "images": sorted([image for image in images if image["image_id"] in contexts[key]["image_ids"]],
                                     key=lambda image: image["image_id"])}) for key in methods})
            except (ValueError, TypeError, KeyError) as exc:
                raise FormalProtocolError("疑点标签扩展无效：" + str(exc)) from exc
        digest = canonical_sha256(sample)
        sealed.append({"sample_id": sample_id, "split": sample["split"], "sample_sha256": digest,
            "labels_sha256": canonical_sha256(labels), "context_sha256": {key: canonical_sha256({"context": contexts[key],
                "images": sorted([image for image in images if image["image_id"] in contexts[key]["image_ids"]], key=lambda image: image["image_id"])}) for key in methods},
            "snapshot": json.loads(json.dumps(sample, ensure_ascii=False, allow_nan=False))})
    if any(len(splits) != 1 for splits in hash_splits.values()):
        raise FormalProtocolError("相同影像内容跨 split 泄漏（包括上下文使用的其他图）")
    if not any(row["split"] == SPLIT_TEST for row in sealed):
        raise FormalProtocolError("正式比较必须有固定 test 样本")
    return sorted(sealed, key=lambda row: row["sample_id"])


def freeze_formal(samples, methods=FORMAL_METHODS):
    sealed = formal_samples(samples, methods)
    payload = {"protocol": FORMAL_PROTOCOL, "methods": list(methods), "samples": sealed,
        "queue": [{"method_id": method, "sample_id": row["sample_id"], "input_context_sha256": row["context_sha256"][method]}
            for method in methods for row in sealed if row["split"] == SPLIT_TEST],
        "limits": ["完整输入与来源为本地声明，未读取原图或业务库核验。", "独立标签与外部执行凭证须另行人工确认；冻结本身不证明真实性。"]}
    return payload | {"manifest_sha256": canonical_sha256(payload)}


def validate_formal(samples, manifest):
    if not isinstance(manifest, dict) or manifest.get("protocol") != FORMAL_PROTOCOL:
        raise FormalProtocolError("manifest 不是 formal_v2")
    actual = freeze_formal(samples, tuple(manifest.get("methods", [])))
    if actual != manifest:
        raise FormalProtocolError("冻结样本/标签/上下文/划分/manifest 有变化，必须新建评测版本，禁止覆盖")
    return actual


def save_formal_manifest(path, payload):
    from pathlib import Path
    target = Path(path)
    if target.suffix.lower() != ".json":
        raise FormalProtocolError("正式 manifest 必须是 JSON 文件")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
