"""现场记录员（capture Agent）：语音转写文本/短文本 → 结构化快报草稿。

不做的事
- 不替人确认工程量：数量只作为"从原话中摘出的候选"，附原文片段，必须由人勾选确认。
- 不做单位换算：原话单位与任务单位不一致时提问，不自动折算。
- 不按照片数估工程量、不把照片识别到的机械台数相加。

施工任务归属（替代"每天选BOQ清单"）
按 工序关键词 / 桩号区间 / 部位名称 / 单位一致性 / 本人近期确认记录 / P6作业时间窗 打分，
给出前三候选与逐项得分依据；置信度不足时追问，由人确认。
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.daily_log import DailyLog
from app.models.fact_ledger import TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.p6 import P6Task
from app.models.siteloop import CaptureDraft
from app.models.workpoint import Workpoint
from app.services.siteloop.agent_runtime import AgentContext, llm_json
from app.services.standard_vocabulary_service import normalize_unit

# ---------------------------------------------------------------- 词典

PROCESS_GROUPS: Dict[str, Tuple[str, ...]] = {
    "clearing": ("清表", "清除表土", "表土", "清场", "clearing", "topsoil"),
    "excavation": ("挖方", "开挖", "土方开挖", "挖土", "excavation", "cut"),
    "fill": ("填方", "填筑", "路基填筑", "回填", "填土", "填砂", "embankment", "fill"),
    "subbase": ("级配碎石", "底基层", "垫层", "subbase"),
    "base": ("水稳", "水泥稳定", "基层", "cement treated", "base course"),
    "asphalt": ("沥青", "面层", "asphalt", "wearing course", "binder course"),
    "culvert": ("涵洞", "管涵", "箱涵", "culvert"),
    "rebar": ("钢筋", "绑扎", "rebar", "reinforcement"),
    "concrete": ("混凝土", "浇筑", "砼", "concrete"),
    "pile": ("桩", "钻孔桩", "成孔", "灌注桩", "pile"),
    "kerb": ("路缘石", "侧石", "kerb", "curb"),
    "drainage": ("排水沟", "边沟", "排水", "drain"),
}

MACHINE_WORDS = ("挖掘机", "挖机", "压路机", "装载机", "铲车", "推土机", "平地机", "自卸车", "渣土车",
                 "摊铺机", "吊车", "起重机", "罐车", "泵车", "洒水车", "钻机", "旋挖钻", "运输车")
SAFETY_CUES = ("安全帽", "安全带", "临边", "无防护", "没防护", "坍塌", "触电", "违规", "隐患", "险情",
               "未戴", "没戴", "高处", "基坑", "超载", "倒车无人", "无人指挥")
QUALITY_CUES = ("裂缝", "蜂窝", "麻面", "压实度不", "不合格", "返工", "沉降", "渗水", "露筋", "离析", "松散")
WEATHER_WORDS = ("雷阵雨", "大雨", "中雨", "小雨", "多云", "阴天", "晴", "阴", "雨")
NON_QUANTITY_UNITS = {"人", "名", "台", "辆", "部", "个人"}

_UNIT_PATTERN = (
    r"(立方米|立方|方|m3|m³|平方米|平米|平方|m2|㎡|m²|延米|公里|km|千米|米|m|吨|t|根|榀|片|孔|座|套|处|个)"
)
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}


def cn_to_number(text: str) -> Optional[Decimal]:
    """简单中文数字（一千二百 / 三十五 / 两万）。认不出返回 None，不猜。"""
    if not text or any(ch not in _CN_DIGITS and ch not in _CN_UNITS and ch != "点" for ch in text):
        return None
    if "点" in text:
        whole, frac = text.split("点", 1)
        base = cn_to_number(whole) if whole else Decimal(0)
        if base is None or any(ch not in _CN_DIGITS for ch in frac):
            return None
        return base + Decimal("0." + "".join(str(_CN_DIGITS[c]) for c in frac))
    total, section, digit = 0, 0, None
    for ch in text:
        if ch in _CN_DIGITS:
            digit = _CN_DIGITS[ch]
        else:
            unit = _CN_UNITS[ch]
            if unit == 10000:
                section = (section + (digit or 0)) * unit
                total += section
                section = 0
            else:
                section += (digit if digit is not None else 1) * unit
            digit = None
    return Decimal(total + section + (digit or 0))


def _to_decimal(raw: str) -> Optional[Decimal]:
    raw = raw.replace(",", "").replace("，", "")
    multiplier = Decimal(1)
    if raw.endswith("万"):
        multiplier, raw = Decimal(10000), raw[:-1]
    try:
        return Decimal(raw) * multiplier
    except InvalidOperation:
        value = cn_to_number(raw)
        return value * multiplier if value is not None else None


def format_decimal(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


_NUM = r"(\d[\d,，]*(?:\.\d+)?万?|[零一二两三四五六七八九十百千万点]+)"


def parse_chainages(text: str) -> List[float]:
    """K3+200 → 3200（米）。"""
    out = []
    for km, m in re.findall(r"[Kk]\s*(\d+)\s*\+\s*(\d{1,3}(?:\.\d+)?)", text or ""):
        out.append(float(km) * 1000 + float(m))
    return out


def chainage_range(text: str) -> Optional[Tuple[float, float]]:
    values = parse_chainages(text)
    if not values:
        return None
    return (min(values), max(values))


def extract_fields(text: str, today: date) -> Dict[str, Any]:
    """从原话抽取候选字段；每项附原文片段（span）作为依据。"""
    text = (text or "").strip()
    fields: Dict[str, Any] = {}
    # 日期
    occurrence, date_span = today, None
    if re.search(r"昨天|昨日", text):
        occurrence, date_span = today - timedelta(days=1), "昨天"
    elif re.search(r"前天", text):
        occurrence, date_span = today - timedelta(days=2), "前天"
    else:
        m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", text)
        if m:
            try:
                occurrence, date_span = date(today.year, int(m.group(1)), int(m.group(2))), m.group(0)
            except ValueError:
                pass
    fields["occurrence_date"] = {"value": occurrence.isoformat(), "span": date_span or "默认今天"}

    # 人数
    m = re.search(_NUM + r"\s*(?:个)?(?:人|名工人|名)", text) or re.search(r"人数\s*" + _NUM, text)
    if m:
        value = _to_decimal(m.group(1))
        if value is not None:
            fields["personnel_count"] = {"value": int(value), "span": m.group(0)}

    # 机械：逐类抽取并分别列出（不以照片识别累加）
    machines, machine_spans, used = [], [], []

    def _free(span):
        return all(span[1] <= a or span[0] >= b for a, b in used)

    for pattern_kind in ("name_first", "count_first"):
        for word in MACHINE_WORDS:
            pattern = (word + r"\s*" + _NUM + r"\s*(?:台|辆|部)") if pattern_kind == "name_first" \
                else (_NUM + r"\s*(?:台|辆|部)\s*" + word)
            for mm in re.finditer(pattern, text):
                n = _to_decimal(mm.group(1))
                if n is not None and _free(mm.span()):
                    used.append(mm.span())
                    machines.append({"name": word, "count": int(n)})
                    machine_spans.append(mm.group(0))
    if machines:
        fields["machinery"] = {"value": machines, "span": "、".join(machine_spans)}
        fields["machinery_count"] = {"value": sum(x["count"] for x in machines), "span": "、".join(machine_spans)}
    else:
        m = re.search(r"(?:机械|设备)\s*" + _NUM + r"\s*(?:台|辆|部)", text)
        if m and _to_decimal(m.group(1)) is not None:
            fields["machinery_count"] = {"value": int(_to_decimal(m.group(1))), "span": m.group(0)}

    # 工程量：第一个工程单位数量；其余候选保留供人选择
    candidates = []
    for mm in re.finditer(_NUM + r"\s*" + _UNIT_PATTERN + r"(?![a-zA-Z])", text):
        raw_unit = mm.group(2)
        after = text[mm.end():mm.end() + 1]
        if raw_unit in NON_QUANTITY_UNITS or (raw_unit == "个" and after == "人"):
            continue
        # 桩号 "K3+200" 中的数字不是工程量
        before = text[max(0, mm.start() - 2):mm.start()]
        if "+" in before or re.search(r"[Kk]\s*\d*$", before):
            continue
        value = _to_decimal(mm.group(1))
        if value is None:
            continue
        unit = normalize_unit({"平方": "m²", "㎡": "m²"}.get(raw_unit, raw_unit))
        candidates.append({"value": format_decimal(value),
                           "unit": unit, "span": mm.group(0)})
    if candidates:
        fields["quantity"] = candidates[0]
        if len(candidates) > 1:
            fields["quantity_alternatives"] = candidates[1:]

    # 天气
    for w in WEATHER_WORDS:
        if w in text:
            fields["weather"] = {"value": "阴" if w == "阴天" else w, "span": w}
            break

    # 桩号
    rng = chainage_range(text)
    if rng:
        fields["chainage"] = {"value": {"from_m": rng[0], "to_m": rng[1]},
                              "span": " ~ ".join(re.findall(r"[Kk]\s*\d+\s*\+\s*\d{1,3}", text))}

    # 工序关键词
    groups = [g for g, words in PROCESS_GROUPS.items() if any(w.lower() in text.lower() for w in words)]
    if groups:
        fields["process_groups"] = {"value": groups, "span": "、".join(
            w for g in groups for w in PROCESS_GROUPS[g] if w.lower() in text.lower())}

    safety = [w for w in SAFETY_CUES if w in text]
    quality = [w for w in QUALITY_CUES if w in text]
    if safety:
        fields["safety_cues"] = {"value": safety, "span": "、".join(safety)}
    if quality:
        fields["quality_cues"] = {"value": quality, "span": "、".join(quality)}
    return fields


def _bigrams(text: str) -> set:
    t = re.sub(r"[\s\W_]+", "", (text or "").lower())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _task_groups(task_text: str) -> List[str]:
    low = task_text.lower()
    return [g for g, words in PROCESS_GROUPS.items() if any(w.lower() in low for w in words)]


async def rank_tasks(ctx: AgentContext, text: str, fields: Dict[str, Any], occurrence: date,
                     user_id: Optional[str]) -> List[dict]:
    """按可解释打分推荐施工任务归属，返回前若干候选（含逐项依据）。"""
    db = ctx.db
    rows = (await db.execute(
        select(WorkTask, Workpoint).join(Workpoint, Workpoint.id == WorkTask.workpoint_id).where(
            WorkTask.project_id == ctx.project_id, WorkTask.status == WorkTaskStatus.open)
    )).all()
    ctx.tool("list_open_tasks", {"project_id": ctx.project_id}, {"count": len(rows)})
    if not rows:
        return []

    # 本人近14天确认过的任务（上下文记忆）
    since = occurrence - timedelta(days=14)
    history: Dict[str, int] = {}
    if user_id:
        logs = (await db.execute(select(DailyLog.work_task_id, DailyLog.date).where(
            DailyLog.project_id == ctx.project_id, DailyLog.created_by == user_id,
            DailyLog.work_task_id.is_not(None), DailyLog.date >= since,
        ))).all()
        for task_id, _ in logs:
            key = normalize_uuid(task_id)
            history[key] = history.get(key, 0) + 1
        ctx.tool("recent_reports_by_user", {"since": since.isoformat()}, {"tasks": len(history)})

    # P6 时间窗：任务映射到的作业是否在当日计划窗口内
    window: Dict[str, str] = {}
    pairs = (await db.execute(select(TaskPlanMapping.work_task_id, P6Task).join(
        P6Task, P6Task.id == TaskPlanMapping.p6_task_id).where(
        TaskPlanMapping.project_id == ctx.project_id, TaskPlanMapping.is_active.is_(True)))).all()
    for task_id, act in pairs:
        start = act.target_start or act.planned_start or act.baseline_start
        end = act.target_end or act.planned_end or act.baseline_end
        if start and end and start <= occurrence <= end + timedelta(days=7):
            window[normalize_uuid(task_id)] = f"{act.task_code} {start.isoformat()}~{end.isoformat()}"
    ctx.tool("p6_window", {"date": occurrence.isoformat()}, {"active_mapped_tasks": len(window)})

    text_groups = set((fields.get("process_groups") or {}).get("value") or [])
    text_range = chainage_range(text)
    q_unit = normalize_unit((fields.get("quantity") or {}).get("unit"))
    text_bi = _bigrams(re.sub(r"[Kk]\s*\d+\s*\+\s*\d+", "", text))
    scored = []
    for task, wp in rows:
        reasons, score = [], 0.0
        label = f"{wp.name} {task.process_name or task.process_code}"
        tgroups = set(_task_groups(f"{task.process_name or ''} {task.process_code} {wp.name}"))
        if text_groups and tgroups & text_groups:
            score += 40
            reasons.append({"factor": "工序", "points": 40, "detail": "原话工序与任务工序一致：" + "、".join(sorted(tgroups & text_groups))})
        elif text_groups and tgroups:
            score -= 15
            reasons.append({"factor": "工序", "points": -15, "detail": "原话工序与任务工序不同"})
        wp_range = chainage_range(f"{wp.name} {wp.location or ''} {wp.code or ''}")
        if text_range and wp_range:
            overlap = min(text_range[1], wp_range[1]) - max(text_range[0], wp_range[0])
            if overlap >= 0:
                score += 35
                reasons.append({"factor": "桩号", "points": 35, "detail": f"桩号区间落在部位 {wp.name} 范围内"})
            else:
                score -= 20
                reasons.append({"factor": "桩号", "points": -20, "detail": "桩号不在该部位范围"})
        name_overlap = len(text_bi & _bigrams(f"{wp.name} {task.process_name or ''}"))
        if name_overlap:
            pts = min(20, name_overlap * 4)
            score += pts
            reasons.append({"factor": "部位名称", "points": pts, "detail": f"与部位/工序名称有{name_overlap}处字词重合"})
        if q_unit and task.unit:
            if normalize_unit(task.unit) == q_unit:
                score += 15
                reasons.append({"factor": "单位", "points": 15, "detail": f"单位一致（{q_unit}）"})
            else:
                score -= 25
                reasons.append({"factor": "单位", "points": -25, "detail": f"原话单位{q_unit}与任务单位{task.unit}不一致"})
        hits = history.get(normalize_uuid(task.id), 0)
        if hits:
            pts = min(15, 6 + hits * 2)
            score += pts
            reasons.append({"factor": "近期记录", "points": pts, "detail": f"本人近14天报过该任务{hits}次"})
        if normalize_uuid(task.id) in window:
            score += 8
            reasons.append({"factor": "P6时间窗", "points": 8, "detail": f"映射作业在计划窗口内：{window[normalize_uuid(task.id)]}"})
        scored.append({"work_task_id": normalize_uuid(task.id), "workpoint_id": normalize_uuid(wp.id),
                       "label": label, "workpoint_name": wp.name, "process_name": task.process_name or task.process_code,
                       "unit": task.unit, "score": round(score, 1), "reasons": reasons,
                       "has_price": task.unit_price is not None})
    scored.sort(key=lambda x: (-x["score"], x["label"]))
    return scored[:5]


def _confidence(cands: List[dict]) -> str:
    if not cands:
        return "none"
    top = cands[0]["score"]
    margin = top - (cands[1]["score"] if len(cands) > 1 else 0)
    if top >= 60 and margin >= 15:
        return "high"
    if top >= 35 and margin >= 8:
        return "medium"
    return "low"


async def _yesterday_defaults(db: AsyncSession, project_id: str, task_id: Optional[str], occurrence: date) -> Optional[dict]:
    if not task_id:
        return None
    log = (await db.execute(select(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.work_task_id == task_id, DailyLog.date < occurrence,
    ).order_by(DailyLog.date.desc(), DailyLog.created_at.desc()).limit(1))).scalar_one_or_none()
    if log is None:
        return None
    return {"daily_log_id": normalize_uuid(log.id), "date": log.date.isoformat(),
            "personnel_count": log.personnel_count, "machinery_count": log.machinery_count,
            "machinery": log.machinery, "crew": log.crew}


async def analyze(ctx: AgentContext, *, text: str, today: date, user_id: Optional[str],
                  image_count: int = 0) -> Dict[str, Any]:
    """返回结构化草稿建议：字段候选、任务候选、需要追问的问题。"""
    fields = extract_fields(text, today)
    ctx.tool("unit_vocabulary", {"text_len": len(text)}, {"fields": sorted(fields)})
    occurrence = date.fromisoformat(fields["occurrence_date"]["value"])
    candidates = await rank_tasks(ctx, text, fields, occurrence, user_id)
    confidence = _confidence(candidates)

    # 可选：语言模型复核候选（只能在候选集合内选择，数量必须出自原话）
    llm_note = None
    if candidates:
        prompt = (
            "你是施工现场记录整理助手。只能从候选任务中选择一个，不得新造任务；"
            "数量必须是原话中出现的数字。输出JSON：{\"work_task_id\":..., \"quantity\":..., \"unit\":..., \"reason\":...}。\n"
            f"原话：{text}\n候选：" + "；".join(f"{c['work_task_id']}={c['label']}({c['unit']})" for c in candidates)
        )
        result = await llm_json(prompt, "只输出JSON，不确定时 work_task_id 置 null。")
        if result:
            data, engine = result
            ids = {c["work_task_id"] for c in candidates}
            chosen = normalize_uuid(data.get("work_task_id")) if data.get("work_task_id") else None
            q = str(data.get("quantity") or "")
            if chosen in ids and (not q or q.replace(".0", "") in text.replace(",", "")):
                ctx.engine = f"rules:v1+{engine}"
                llm_note = data.get("reason")
                if chosen != candidates[0]["work_task_id"]:
                    candidates.sort(key=lambda c: c["work_task_id"] != chosen)
                    confidence = "medium"
            else:
                ctx.engine = f"rules:v1(+{engine}输出未通过校验已忽略)"

    top = candidates[0] if candidates else None
    defaults = await _yesterday_defaults(ctx.db, ctx.project_id, top["work_task_id"] if top else None, occurrence)
    if defaults:
        ctx.tool("previous_report_defaults", {"work_task_id": top["work_task_id"]}, {"date": defaults["date"]})

    questions = []
    if confidence in ("low", "none"):
        questions.append({"key": "work_task_id", "prompt": "这条记录属于哪个施工任务？", "options": [
            {"value": c["work_task_id"], "label": c["label"]} for c in candidates[:3]]})
    elif confidence == "medium":
        questions.append({"key": "work_task_id", "prompt": f"是「{top['label']}」吗？", "options": [
            {"value": c["work_task_id"], "label": c["label"]} for c in candidates[:3]]})
    if "quantity" not in fields:
        questions.append({"key": "quantity", "prompt": f"今天完成了多少？（单位：{top['unit'] if top and top['unit'] else '请填写'}）"})
    elif top and top.get("unit") and normalize_unit(top["unit"]) != normalize_unit(fields["quantity"]["unit"]):
        questions.append({"key": "quantity", "prompt": f"原话单位是 {fields['quantity']['unit']}，任务按 {top['unit']} 计量，请按 {top['unit']} 重新填写数量（系统不自动换算）"})
    if "personnel_count" not in fields:
        q = {"key": "personnel_count", "prompt": "现场多少人？"}
        if defaults and defaults.get("personnel_count") is not None:
            q["default"] = defaults["personnel_count"]
            q["default_source"] = f"沿用 {defaults['date']} 同任务日报"
        questions.append(q)
    if "machinery_count" not in fields:
        q = {"key": "machinery_count", "prompt": "投入几台机械？"}
        if defaults and defaults.get("machinery_count") is not None:
            q["default"] = defaults["machinery_count"]
            q["default_source"] = f"沿用 {defaults['date']} 同任务日报"
        questions.append(q)
    if image_count == 0:
        questions.append({"key": "photo", "prompt": "拍一张现场照片作佐证（审批需要至少1张）"})

    hints = []
    if fields.get("safety_cues"):
        hints.append({"agent": "safety", "text": "原话提到 " + fields["safety_cues"]["span"] + "，已提示安全巡检员复核"})
    if fields.get("quality_cues"):
        hints.append({"agent": "quality", "text": "原话提到 " + fields["quality_cues"]["span"] + "，已提示质量检查员复核"})

    return {
        "fields": fields, "candidates": candidates, "attribution_confidence": confidence,
        "questions": questions, "defaults": defaults, "hints": hints, "llm_note": llm_note,
        "boundary": "以上均为AI整理建议；数量与归属须由报量人确认，提交后进入独立审核，批准后才计入实绩账本。",
    }
