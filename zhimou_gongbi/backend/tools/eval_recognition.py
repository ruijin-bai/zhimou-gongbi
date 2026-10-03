"""AI 识别评测 —— 用自有数据回答「AI 到底准不准、有多大用」

## 为什么必须有

竞赛答辩最大的风险不是"功能少"，而是被问一句「你说 AI 能识别现场，
**准确率是多少？**」—— 没有自建评测集，就只能给演示观感，等于没有证据。

## 评测集从哪来（诚实标注，不吹）

本工具**不制造标注**，只从系统已有的人工产物里提取弱标注：

    影像 → 识别结果 → 生成日报草稿 → **技术员/项目经理逐字改定并批准**

那条**人工批准后的日报正文**就是一次真实的人工判断。拿它作为该影像当日
识别结果的真值，属于**弱标注（weak label）**，它有两个已知偏差，报告里会写明：
1. 日报正文是汇总/润色后的文本，通常比模型输出更长更完整 → **严格一致率必然偏低**，
   此时应看"宽容命中率"（归一化包含 / 词元重合）；
2. 日报是"一个班次"的记录，而影像是班次中的一张 → 影像未必覆盖日报全部内容。

要得到严格意义上的评测集，需要**独立双盲标注**（同一张图由 2 名技术人员
各自独立标注再取一致部分）。本工具提供 `--template` 生成待标注清单，
供人工按此规范补齐 —— 未标注的样本不会混进指标里。

## 两种评分模式

- 默认（离线）：读取库中**已有**的识别结果评分。零成本、可复跑，用于回归对比。
- `--live`：真正重新调用 AI 识别（注意：实测单张 48–61 秒，100 张需 80 分钟以上，
  且内网受限时可能失败）。用于评测新提示词版本。

用法：
    python tools/eval_recognition.py --bootstrap 120            # 生成弱标注评测集
    python tools/eval_recognition.py --run                      # 离线评分 + 出报告
    python tools/eval_recognition.py --template 100              # 生成人工双盲标注清单
    python tools/eval_recognition.py --run --live --set <file>   # 真调用 AI 重新评测
"""
import argparse
import asyncio
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# T12 严格评分内核：类型感知判定（数值/单位/类别/拒答分开）。默认口径仍是历史宽容口径，
# 但两者必须在同一份工具里，避免"两套口径各算一套数"。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_scoring  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent / "eval_set"
DEFAULT_SET = EVAL_DIR / "leki_weak_labels.jsonl"


def _strict_compare(field_key: str, expected: Any, actual: Any):
    """严格口径下的字段比对（转发到 T12 内核，便于集中维护判定规则）。"""
    return eval_scoring.compare_field(field_key, expected, actual)

# 参与评测的字段（键为识别结果字段名；日报侧字段名不同，见 DAILY_LOG_FIELD）
EVAL_FIELDS = (
    "construction_part", "process", "personnel",
    "machinery", "materials", "completion_status", "issues",
)
FIELD_LABELS = {
    "construction_part": "施工部位",
    "process": "工序内容",
    "personnel": "人员投入",
    "machinery": "机械投入",
    "materials": "材料使用",
    "completion_status": "完成状态",
    "issues": "现场问题",
}
DAILY_LOG_FIELD = {
    "construction_part": "construction_part",
    "process": "process",
    "personnel": "personnel",
    "machinery": "machinery",
    "materials": "materials",
    "completion_status": "completion",
    "issues": "issues",
}

# ------------------------------------------------------------------ 文本归一化

_PUNCT = re.compile(r"[\s，,。.、；;：:!！?？·\-—~～\"'“”‘’()（）\[\]【】<>《》/\\|]+")
_CN_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
_CN_NUM_SEQ = re.compile(r"[一二两三四五六七八九十]+")


def _cn_to_int(text: str) -> Optional[int]:
    """中文数字转阿拉伯（覆盖 1–99，足够涵盖"十六人""二十台"这类现场写法）。

    只替换**数字串整体**：早期逐字替换会把"十六人"变成"十6人"，
    归一化不彻底会让本该命中的样本被判未命中，指标无端变低。
    """
    if not text:
        return None
    if text == "十":
        return 10
    if "十" in text:
        head, _, tail = text.partition("十")
        tens = _CN_DIGITS.get(head, 1) if head else 1
        ones = _CN_DIGITS.get(tail, 0) if tail else 0
        return tens * 10 + ones
    if len(text) == 1:
        return _CN_DIGITS.get(text)
    # 多位纯数字（如"一二"）按逐位拼接更贴近口语习惯
    if all(ch in _CN_DIGITS for ch in text):
        return int("".join(str(_CN_DIGITS[ch]) for ch in text))
    return None


def normalize_text(value: Any) -> str:
    """归一化：去空白与标点、小写、中文数字转阿拉伯。

    目的是让"16 人"、"16人"、"十六人" 视为同一答案 —— 否则指标反映的是
    格式差异而不是识别能力差异。
    """
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = _CN_NUM_SEQ.sub(lambda m: str(_cn_to_int(m.group()) or m.group()), text)
    text = _PUNCT.sub("", text)
    return text


def token_set(text: str) -> set:
    """粗分词：连续数字/字母为一簇，中文按双字滑窗。

    不引入分词依赖（项目约定禁止新增依赖），对"工序描述"这类短文本足够。
    """
    text = normalize_text(text)
    if not text:
        return set()
    tokens = set(re.findall(r"[a-z]+|\d+", text))
    han = re.findall(r"[\u4e00-\u9fff]+", text)
    for seg in han:
        if len(seg) <= 2:
            tokens.add(seg)
        else:
            tokens.update(seg[i:i + 2] for i in range(len(seg) - 1))
    return tokens


def score_field(expected: Any, actual: Any, contain_threshold: float = 0.6) -> str:
    """字段级对照结果：exact（严格一致）/ contain（宽容命中）/ miss（未命中）。

    宽容判定用**双向包含**或**词元重合率**：
    - 日报正文常把模型短句写成完整句子（"完成2片" vs "完成清除表土1570m²，累计16%"），
      只做严格比较会把"部分正确"全部算错，指标失真；
    - 但宽容也不能放进无关内容，故要求包含关系或 ≥60% 词元重合。
    """
    exp, act = normalize_text(expected), normalize_text(actual)
    if not exp and not act:
        return "exact"
    if not exp or not act:
        return "miss"
    if exp == act:
        return "exact"
    if exp in act or act in exp:
        return "contain"
    e_tok, a_tok = token_set(expected), token_set(actual)
    if e_tok and a_tok:
        overlap = len(e_tok & a_tok) / min(len(e_tok), len(a_tok))
        if overlap >= contain_threshold:
            return "contain"
    return "miss"


@dataclass
class FieldStat:
    exact: int = 0
    contain: int = 0
    miss: int = 0
    labeled: int = 0

    @property
    def scored(self) -> int:
        return self.exact + self.contain + self.miss

    @property
    def exact_rate(self) -> Optional[float]:
        return round(self.exact * 100.0 / self.scored, 1) if self.scored else None

    @property
    def hit_rate(self) -> Optional[float]:
        """宽容命中率（严格一致 + 宽容命中）"""
        return round((self.exact + self.contain) * 100.0 / self.scored, 1) if self.scored else None


@dataclass
class EvalReport:
    samples: int = 0
    scored_samples: int = 0
    skipped: int = 0
    excluded_not_ai: int = 0          # 非真实 AI 产出（demo / rule_engine / unknown）
    excluded_reasons: Dict[str, int] = field(default_factory=dict)
    fields: Dict[str, FieldStat] = field(default_factory=dict)
    failures: List[Dict[str, Any]] = field(default_factory=list)
    # 严格口径（T12）下记录的具体问题：数值不一致 / 单位不一致 / 该拒答却编造 / 漏答
    strict_issues: List[Dict[str, Any]] = field(default_factory=list)
    strict: bool = False
    scoring_protocol: str = "legacy_loose"
    mode: str = "offline"
    prompt_version: str = ""
    set_path: str = ""
    label_kind: str = ""

    def stat(self, key: str) -> FieldStat:
        return self.fields.setdefault(key, FieldStat())

    def exclude(self, reason: str) -> None:
        self.excluded_not_ai += 1
        self.excluded_reasons[reason] = self.excluded_reasons.get(reason, 0) + 1


# ------------------------------------------------------------------ 评测集读写

def load_set(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"评测集不存在：{path}\n先执行：python tools/eval_recognition.py --bootstrap")
    samples = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            samples.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"评测集第 {line_no} 行不是合法 JSON：{exc}") from exc
    return samples


def write_set(path: Path, samples: List[Dict[str, Any]], header: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(header)
        for sample in samples:
            fh.write(json.dumps(sample, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ 构建评测集

BOOTSTRAP_HEADER = (
    "# 智眸·工笔 AI 识别评测集（弱标注）\n"
    "# 来源：已批准日报的正文 + 该日报绑定影像的识别结果\n"
    "# 性质：弱标注 —— 真值取自人工改定并批准的日报正文，非独立双盲标注。\n"
    "#   已知偏差 1：日报正文是汇总润色后的文本，比模型输出更长 → 严格一致率偏低；\n"
    "#   已知偏差 2：日报记一个班次，影像是班次中的一张 → 影像未必覆盖日报全部内容。\n"
    "# 每行：{\"image_id\", \"labels\": {字段: 真值}, \"provenance\": {...}}\n"
)


def _image_file_exists(file_path: Optional[str]) -> bool:
    """影像文件是否真实存在。

    ⚠️ 必须校验：库里 511 张影像只有 175 张文件在磁盘上（demo 灌数没落文件）。
    评测集若收进"文件不存在"的样本，`--live` 会在识别阶段全部失败
    （报「原始影像文件不存在或无法读取」），等于白跑一轮。
    """
    if not file_path:
        return False
    candidate = Path(file_path)
    if not candidate.is_absolute():
        candidate = BACKEND_DIR / str(file_path).replace("\\", "/")
    return candidate.exists()


async def bootstrap(limit: int, project_code: Optional[str]) -> Tuple[List[Dict[str, Any]], int, int]:
    """从"已批准日报 + 绑定影像（文件存在）"提取弱标注样本。

    返回 (样本, 候选日报数, 因文件缺失跳过的影像数)。
    `predicted` 取库中已有识别结果；没有则为 None，留给 `--live` 回填。
    """
    from sqlalchemy import select

    from app.database import async_session_factory, init_db
    from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.recognition import RecognitionResult

    await init_db()
    samples: List[Dict[str, Any]] = []
    seen_images: set = set()
    missing_files = 0

    async with async_session_factory() as db:
        query = (
            select(DailyLog)
            .where(DailyLog.status == DailyLogStatus.submitted)
            .order_by(DailyLog.date.desc())
        )
        if project_code:
            project = (await db.execute(
                select(Project).where(Project.code == project_code)
            )).scalar_one_or_none()
            if not project:
                raise SystemExit(f"项目不存在：{project_code}")
            query = query.where(DailyLog.project_id == project.id)

        logs = (await db.execute(query)).scalars().all()
        for log in logs:
            if len(samples) >= limit:
                break
            image_rows = (await db.execute(
                select(SiteImage.id, SiteImage.file_path)
                .join(DailyLogImage, DailyLogImage.image_id == SiteImage.id)
                .where(DailyLogImage.daily_log_id == log.id)
            )).all()
            if not image_rows:
                continue
            # 选第一张文件真实存在的影像作为样本对象
            chosen = None
            for image_id, file_path in image_rows:
                if _image_file_exists(file_path):
                    chosen = (image_id, file_path)
                    break
                missing_files += 1
            if chosen is None:
                continue
            image_id = chosen[0]
            key = str(image_id)
            if key in seen_images:
                continue

            labels = {}
            for rec_field, log_field in DAILY_LOG_FIELD.items():
                value = getattr(log, log_field, None)
                if value is not None and str(value).strip():
                    labels[rec_field] = str(value).strip()
            if not labels:
                continue
            seen_images.add(key)

            rec = (await db.execute(
                select(RecognitionResult).where(RecognitionResult.image_id == image_id)
            )).scalar_one_or_none()
            samples.append({
                "image_id": key,
                "labels": labels,
                "predicted": ({f: getattr(rec, f, None) for f in EVAL_FIELDS} if rec else None),
                "provenance": {
                    "kind": "weak_label_from_approved_log",
                    "daily_log_id": str(log.id),
                    "log_date": str(log.date),
                    "recognition_source": (rec.source.value if rec and rec.source else None),
                    "ai_provider": rec.ai_provider if rec else None,
                    "has_local_file": True,
                },
            })
    return samples, len(logs), missing_files


# ------------------------------------------------------------------ 评分

def score(samples: List[Dict[str, Any]], mode: str, set_path: Path,
          prompt_version: str, label_kind: str,
          include_non_ai: bool = False, strict: bool = False, formal_v2: bool = False) -> EvalReport:
    """评分。

    `strict=True` 时改用 `tools/eval_scoring.py` 的**类型感知**判定（T12）：
    数值与单位分开严格比对、拒答单独统计、类别不做宽容命中。
    默认 `strict=False` 保持历史口径，便于与既有报告对比（口径切换要显式，不能悄悄变）。
    """
    report = EvalReport(mode=mode, prompt_version=prompt_version,
                        set_path=str(set_path), label_kind=label_kind, strict=strict)
    report.scoring_protocol = "formal_v2" if strict and formal_v2 else "legacy_t12" if strict else "legacy_loose"
    report.samples = len(samples)
    for sample in samples:
        labels = sample.get("labels") or {}
        predicted = sample.get("predicted")
        if predicted is None:
            report.skipped += 1
            continue
        # ⚠️ 必须排除非真实 AI 产出：库里 133 条识别结果中有 120 条是 demo 数据
        # （字段值是「施工部位（演示）」这类占位文本）。把它们算进指标会得出
        # "施工部位准确率 0%" 的**假结论**——那不是模型差，是数据根本不该参与评测。
        source = str((sample.get("provenance") or {}).get("recognition_source") or "unknown")
        if not include_non_ai and source != "ai":
            report.exclude(source)
            continue
        report.scored_samples += 1
        for f in EVAL_FIELDS:
            if f not in labels:
                continue
            stat = report.stat(f)
            stat.labeled += 1
            if strict:
                outcome = eval_scoring.compare_field_formal_v2(f, labels[f], predicted.get(f)) if formal_v2 else _strict_compare(f, labels[f], predicted.get(f))
                verdict = "exact" if outcome.status in (
                    eval_scoring.EXACT, eval_scoring.REFUSAL_MATCH,
                ) else "miss"
                if outcome.status in (
                    eval_scoring.VALUE_MISMATCH, eval_scoring.UNIT_MISMATCH,
                    eval_scoring.REFUSAL_WRONG, eval_scoring.REFUSAL_FALSE,
                ):
                    report.strict_issues.append({
                        "field": f,
                        "status": outcome.status,
                        "detail": outcome.detail,
                        "expected": labels[f],
                        "actual": predicted.get(f),
                    })
            else:
                verdict = score_field(labels[f], predicted.get(f))
            setattr(stat, verdict, getattr(stat, verdict) + 1)
            if verdict == "miss" and len(report.failures) < 40:
                report.failures.append({
                    "image_id": sample.get("image_id"),
                    "field": f,
                    "field_label": FIELD_LABELS.get(f, f),
                    "expected": labels[f],
                    "actual": predicted.get(f),
                })
    return report


def render_report(report: EvalReport, total_logs: int = 0) -> str:
    lines = []
    lines.append(f"# AI 识别评测报告（{date.today().isoformat()}）\n")
    lines.append(f"评分口径：`{report.scoring_protocol}`。\n")
    lines.append("## 一、这份报告能说明什么、不能说明什么\n")
    lines.append(
        "**能说明**：在自有数据上，模型输出与「人工改定并批准后的日报正文」的逐字段吻合程度，"
        "以及换提示词/换模型后的相对变化。\n\n"
        "**不能说明**：绝对准确率。真值取自人工批准的日报正文，属**弱标注**，"
        "存在两处已知偏差（下方第三节详列）。要做严格评测需按 `--template` "
        "生成的清单做**独立双盲标注**。\n"
    )

    lines.append("## 二、总览\n")
    lines.append(f"- 评测模式：**{'真调用 AI（live）' if report.mode == 'live' else '离线（读库中已有识别结果）'}**")
    lines.append(f"- 评测集：`{report.set_path}`")
    lines.append(f"- 真值性质：{report.label_kind}")
    lines.append(f"- 提示词版本：`{report.prompt_version}`")
    lines.append(f"- 样本数：**{report.samples}**（参与评分 {report.scored_samples}，无识别结果跳过 {report.skipped}）")
    if report.excluded_not_ai:
        detail = "、".join(f"{k} {v} 条" for k, v in sorted(report.excluded_reasons.items()))
        lines.append(
            f"- **已排除非真实 AI 产出 {report.excluded_not_ai} 条**（{detail}）\n"
            "  —— demo / rule_engine 属占位结果，纳入评分会得出「准确率 0%」的**假结论**"
            "（错的是数据不是模型）。需要对照时可加 `--include-non-ai`。"
        )
    if total_logs:
        lines.append(f"- 候选池：已批准日报 {total_logs} 篇")
    if report.scored_samples == 0:
        lines.append(
            "\n> ⛔ **没有可评分的真实 AI 样本。** 当前库里识别结果绝大多数是 demo 产出，"
            "真实 AI 识别样本不足。本报告此时**只能说明「尚未具备评测条件」，"
            "不构成任何准确率结论**。\n"
            "> 补齐方式：① 用 `--run --live --limit 10` 真调用 AI 生成样本"
            "（实测单张 48–61 秒，需集团内网）；② 或按第七节做人工双盲标注。"
        )
    elif report.scored_samples < 100:
        lines.append(
            f"\n> ⚠️ **当前可评分样本 {report.scored_samples} < 100**，指标只能作为趋势参考，"
            "不足以支撑「准确率 X%」的定量结论。补齐方式见第七节。"
        )
    lines.append("")

    lines.append("## 三、逐字段结果\n")
    lines.append("| 字段 | 标注样本 | 严格一致 | 宽容命中 | 未命中 | 严格一致率 | 宽容命中率 |")
    lines.append("|---|---|---|---|---|---|---|")
    for f in EVAL_FIELDS:
        stat = report.fields.get(f)
        if not stat or not stat.scored:
            lines.append(f"| {FIELD_LABELS[f]} | 0 | - | - | - | - | - |")
            continue
        lines.append(
            f"| {FIELD_LABELS[f]} | {stat.labeled} | {stat.exact} | {stat.contain} | {stat.miss} "
            f"| {stat.exact_rate}% | **{stat.hit_rate}%** |"
        )
    lines.append("")
    lines.append(
        "> 口径说明：**严格一致**要求归一化后完全相同；**宽容命中**允许双向包含或词元重合 ≥60%。\n"
        "> 日报正文是汇总润色后的文本（如模型输出「完成2片」，日报写「完成T梁架设2片，累计16%」），\n"
        "> 因此**严格一致率天然偏低，应以宽容命中率为主要参考**，同时看未命中样本找改进点。\n"
    )

    if report.failures:
        lines.append("## 四、未命中样本（最多列 40 条，用于定位改进点）\n")
        lines.append("| 字段 | 人工真值 | 模型输出 |")
        lines.append("|---|---|---|")
        for item in report.failures[:40]:
            exp = str(item["expected"]).replace("|", "\\|")[:80]
            act = str(item["actual"]).replace("|", "\\|")[:80] if item["actual"] else "（空）"
            lines.append(f"| {item['field_label']} | {exp} | {act} |")
        lines.append("")

    lines.append("## 五、已知偏差（必须与指标一起读）\n")
    lines.append(
        "1. **日报正文比模型输出更长更完整** → 严格一致率偏低，这是口径问题不是识别问题；\n"
        "2. **日报记一个班次，影像是班次中的一张** → 影像未必覆盖日报全部内容（如日报写了"
        "「材料用量」但那张照片里没有材料）；\n"
        "3. **模型可能通过元数据（分项名）得到提示**，指标反映的是「识别 + 上下文」的整体效果，"
        "不是纯视觉能力；\n"
        "4. 弱标注由**单一**人工判断形成，没有双人独立标注的一致性校验。\n"
    )

    lines.append("## 六、怎么再跑一次\n")
    lines.append("```bash")
    lines.append("# 离线（读库中已有识别结果，零成本、可复跑）")
    lines.append("python tools/eval_recognition.py --run")
    lines.append("")
    lines.append("# 真调用 AI（换提示词/换模型后对比；实测单张 48–61 秒，谨慎定样本量）")
    lines.append("python tools/eval_recognition.py --run --live --limit 10")
    lines.append("```\n")

    lines.append("## 七、把样本补到 100 张（并升级为强标注）\n")
    lines.append("```bash")
    lines.append("python tools/eval_recognition.py --bootstrap 120   # 扩充弱标注样本")
    lines.append("python tools/eval_recognition.py --template 100    # 生成双盲标注清单")
    lines.append("```")
    lines.append(
        "双盲规范：同一张图由 2 名现场技术人员**各自独立**填写 7 个字段后比对，"
        "不一致的条目交由第三人裁定；裁定的结果才是可用于对外宣称的强标注真值。\n"
    )
    return "\n".join(lines)


# ------------------------------------------------------------------ 真调用 AI

async def run_live(samples: List[Dict[str, Any]], limit: int,
                   set_path: Optional[Path] = None) -> None:
    """真调用识别服务回填 predicted（慢且依赖内网，样本量要克制）。

    每张识别完**立即回写评测集**：单张 48–61 秒，100 张要 80 分钟以上，
    中途中断若全部丢失，等于这一轮时间和 API 额度都白花。
    """
    from app.ai.factory import AIServiceFactory
    from app.database import async_session_factory, init_db

    await init_db()
    # ⚠️ 必须同步运行时配置：AI 密钥实际存在数据库 system_config（加密）里，
    # 由后端**启动时**同步进 provider 单例（main.py 里调 sync_runtime_config）。
    # 独立脚本若不调这一步，就会报「未配置 AI_API_KEY」——
    # 明明系统配好了却跑不起来，属于工具自身的缺陷而非配置问题。
    await AIServiceFactory.sync_runtime_config()
    status = AIServiceFactory.get_status()
    print(f"  AI 运行时状态：{status}")
    if not status.get("available"):
        raise SystemExit(
            "AI 识别服务不可用（未配置密钥）。\n"
            "请先在「系统设置 → 模型配置」填好密钥，或改用离线评分：去掉 --live。"
        )

    from app.services.recognition_service import RecognitionService

    done = failed = skipped_done = 0
    total = min(limit, len(samples))
    async with async_session_factory() as db:
        for sample in samples:
            if done >= limit:
                break
            # 已有识别结果就跳过：单张 48–61 秒，重复调用纯属浪费额度与时间
            if sample.get("predicted"):
                skipped_done += 1
                continue
            try:
                data = await RecognitionService.recognize_single(sample["image_id"], db)
            except Exception as exc:  # noqa: BLE001 — 单张失败不整体中断
                print(f"  识别失败 {sample['image_id'][:8]}…: {exc}")
                sample["predicted"] = None
                failed += 1
                continue
            await db.commit()
            sample["predicted"] = {f: data.get(f) for f in EVAL_FIELDS}
            done += 1
            print(f"  已识别 {done}/{total}（失败 {failed}）: {sample['image_id'][:8]}…", flush=True)
            if set_path:
                write_set(set_path, samples, BOOTSTRAP_HEADER)
    print(f"  本轮识别完成：成功 {done}，失败 {failed}，已有结果跳过 {skipped_done}")


# ------------------------------------------------------------------ 主流程

async def main_async(args) -> int:
    set_path = Path(args.set) if args.set else DEFAULT_SET

    if args.template:
        from app.ai.prompts import PROMPT_VERSION
        EVAL_DIR.mkdir(parents=True, exist_ok=True)
        out = EVAL_DIR / "annotation_template.jsonl"
        write_set(out, [
            {"image_id": "<待填写>", "labels": {f: "" for f in EVAL_FIELDS},
             "annotator_a": "", "annotator_b": "", "adjudicated": False}
        ] * 0, "# 双盲标注清单（模板）\n" + f"# 目标样本量：{args.template}\n"
            + "# 每行：{\"image_id\", \"labels\": {7 字段真值}, \"annotator_a\", \"annotator_b\", \"adjudicated\"}\n")
        # 附带把当前可用影像清单导出，便于直接挑选标注对象
        from sqlalchemy import select
        from app.database import async_session_factory, init_db
        from app.models.image import SiteImage
        await init_db()
        async with async_session_factory() as db:
            rows = (await db.execute(select(SiteImage.id).limit(args.template))).scalars().all()
        write_set(out, [
            {"image_id": str(i), "labels": {f: "" for f in EVAL_FIELDS},
             "annotator_a": "", "annotator_b": "", "adjudicated": False}
            for i in rows
        ], "# 双盲标注清单：填入 7 字段真值，两名标注人各自独立填写后比对\n"
           "# 提示词版本：" + PROMPT_VERSION + "\n")
        print(f"已生成 {len(rows)} 条待标注样本：{out}")
        print("规范：2 名现场技术人员各自独立填写，不一致处由第三人裁定。")
        return 0

    if args.bootstrap:
        samples, total_logs, missing = await bootstrap(args.bootstrap, args.project)
        if not samples:
            print("未提取到可用样本（需要：已批准日报 + 绑定影像且文件在本地）")
            return 1
        write_set(set_path, samples, BOOTSTRAP_HEADER)
        print(f"已生成弱标注评测集：{set_path}")
        print(f"  样本 {len(samples)} 条 / 候选池 {total_logs} 篇已批准日报")
        print(f"  因影像文件缺失跳过 {missing} 张（这些样本会让 --live 必然失败，故不收录）")
        have_pred = sum(1 for s in samples if s.get('predicted'))
        print(f"  其中已有识别结果可直接离线评分：{have_pred} 条")
        return 0

    samples = load_set(set_path)
    # ⚠️ --limit 只控制"本轮跑多少/评多少"，**绝不能先截断再写回文件**：
    # 早期实现先 samples = samples[:limit] 再 write_set(samples)，
    # 于是 `--limit 2` 把 100 条评测集写成了 2 条 —— 评测集是不可再生的资产，
    # 这种"顺手截断"会静默毁掉已积累的样本与预测结果。
    # 因此：limit 只作用于本次执行（run_live 内部 / 评分时的副本），写回始终用完整列表。

    from app.ai.prompts import prompt_version
    mode = "live"
    if args.live:
        await run_live(samples, args.limit or len(samples), set_path)
        if args.limit:
            # 评分只看本轮识别的部分，但文件里保留全部样本
            evaluated = [s for s in samples if s.get("predicted")][-args.limit:]
        else:
            evaluated = samples
    else:
        mode = "offline"
        evaluated = samples[: args.limit] if args.limit else samples
        if all(s.get("predicted") is None for s in samples):
            print("评测集内没有 predicted（识别结果），且未指定 --live —— 无内容可评。")
            return 1

    label_kind = "弱标注（取自人工批准后的日报正文，非独立双盲标注）"
    report = score(evaluated, mode, set_path, prompt_version(), label_kind,
                   include_non_ai=args.include_non_ai, strict=getattr(args, "strict", False), formal_v2=getattr(args, "strict", False))
    text = render_report(report)

    out_dir = BACKEND_DIR.parent.parent / "outputs_wb"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"AI识别评测报告-{date.today().isoformat()}.md"
    out_path.write_text(text, encoding="utf-8", newline="\n")

    print(text[:1200])
    print(f"\n报告已写入：{out_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 识别评测（弱标注 + 可复跑）")
    parser.add_argument("--bootstrap", type=int, metavar="N", help="从人工批准日报生成 N 条弱标注样本")
    parser.add_argument("--project", help="限制项目编码，如 LEKKI-LOT1-LOT2")
    parser.add_argument("--run", action="store_true", help="评分并输出报告")
    parser.add_argument("--live", action="store_true", help="真调用 AI 识别（慢，需内网）")
    parser.add_argument("--limit", type=int, help="最多评/识别多少条")
    parser.add_argument("--set", help="评测集路径（默认 tools/eval_set/leki_weak_labels.jsonl）")
    parser.add_argument("--template", type=int, metavar="N", help="生成 N 条双盲标注清单")
    parser.add_argument("--include-non-ai", action="store_true",
                        help="把 demo/rule_engine 占位结果也纳入评分（默认排除，仅用于对照）")
    parser.add_argument("--strict", action="store_true", help="使用 formal_v2 完整数值/单位/拒答口径；正式三方法冻结比较使用 tools/eval_compare.py")
    args = parser.parse_args()

    if not (args.bootstrap or args.run or args.template):
        parser.print_help()
        return 0
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
