"""保节点问答中的时间条件和指代。解析只产生假设，不改动计划或现场实绩。"""
import re
import unicodedata

from .node_field import title

_DIGITS = "零一二三四五六七八九"
_CN = re.compile(r"[零〇一二两三四五六七八九十百千万]+(?=个?工作日|天|日|周|小时|台|名工人|个人|人|米)")
ARRIVAL = re.compile(r"晚到|迟到|早到|推迟|延后|延期|延误|延迟|晚了?\s*[\d几]|提前.{0,8}(?:到|进场)|"
                     r"(?:设备|机械|机具).{0,12}(?:按|正常|到|进场|提前|如期|晚|延|时间)|(?:到场|进场|到货|到位|没到|早了?\d)")
_NORMAL = re.compile(r"(?:按(?:照)?原?(?:定)?(?:计划|时间|日期)|正常|照常|准点|如期|按时|准时|按期)"
                     r"(?:进场|到场|抵达|到位|到货|到)?|(?:没(?:有)?|不(?:会)?|未|并未|无)(?:再)?(?:晚到?|迟到|延误|延期|延迟|推迟)")
_OFFSET = re.compile(r"(提前|早到?|迟到|晚到?|延后|延迟|延误|延期|推迟)(?:了|约|整)?(\d{1,4})(天|日)(?!半|多|左右)")
_UNCERTAIN = re.compile(r"未知|不明|不详|未定|不确定|不清楚|没定|未确定|还没到|尚未到|未到场|没到|未能|不可能|来不及|不能按|无法按|没按|并非按|不是按|不能如期|无法如期|无法正常|赶不上|无法确认|待定|待核|说不准|不一定|不知道|没到场")
_TIME_HINT = "请确认设备相对计划提前或晚到的自然日数（0 至 365 的整数），也可直接说按计划进场。"
_RESET = re.compile(r"清空|清除|重置|重新开始|从头(?:算|来)|取消(?:所有|全部|原有|之前的)?(?:假设|条件)|不沿用(?:原|上|之前)")
_SWITCH = re.compile(r"(?:另一个|别的|其他|其它|下一个|换一?个|其他的)(?:工点|节点|里程碑|目标)|换(?:个)?(?:目标|节点)")
_ID = re.compile(r"(?<![a-z0-9])([a-z][a-z0-9_.-]*\d)(?![a-z0-9])", re.I)


def _number(m):
    s = m[0].replace("两", "二").replace("〇", "零")
    if not re.search("[十百千万]", s):
        return "".join(str(_DIGITS.index(x)) for x in s)
    if not re.fullmatch(r"(?:[一二三四五六七八九]百)?零?(?:[一二三四五六七八九]?十)?[一二三四五六七八九]?", s):
        return s
    total = digit = 0
    for x in s:
        if x in "百十":
            total += (digit or 1) * (100 if x == "百" else 10)
            digit = 0
        else:
            digit = _DIGITS.index(x)
    return str(total + digit)


def normalize(q):
    return _CN.sub(_number, unicodedata.normalize("NFKC", q))


def reset(q):
    return bool(_RESET.search(q) and not re.search(r"(?:清空|清除|重置)(?:价格|预算|报价|费用|单价|借调|到场)", q))


def arrival(q, prior):
    """offset 为有符号的自然日，None 表示没有可靠的日期。排程约束另取非负延误。"""
    s = re.sub(r"\s+", "", q)

    def result(kind, offset=None, reason=""):
        return dict(kind=kind, offset=offset, reason=reason)

    if re.search(r"(?:清空|重置|取消|撤销)(?:设备)?(?:晚到|到场|延误|推迟)", s):
        return result("baseline")
    if re.search(r"(?:按计划|按原计划|正常|按时|如期|准时)(?:进场|到场|到位)",s):
        s = re.sub(r"(?:不用|不按|别按)(?:设备)?(?:晚到?|延迟|推迟)\d+(?:天|日)", "", s)
    if not ARRIVAL.search(s) and not re.search(r"(?:如期|正常|按计划|按原计划|准时|按时|按期)(?:进场|到|[算呢了?]|$)", s):
        return prior or result("baseline")
    # 单独说“到位了吗”只是在问证据，不能把它当作到场承诺。
    negated = re.search(r"(?:不|没|未|并非)(?:会|能|法|有|是|可能|可以)?(?:准时|按|如期|正常|照常|准点|及时)", s)
    question = re.search(r"(?:到场|进场|到位|到货)(?:日期|时间)?(?:是)?(?:几|哪|什么|了?吗|了?没)", s)
    if negated or question or _UNCERTAIN.search(s):
        return result("pending", reason="设备到场时间待核。" + _TIME_HINT)
    s = re.sub(r"(?:不用|不再按|不要按|不是|并非|并不|不按)(?:设备)?(?:晚到?|推迟|延误|迟到|提前)了?\d+(?:天|日)", "", s)
    s = re.sub(r"(?:没有|没|未|并未|不)(?:提前|早到)(?:到场|进场|到)?", "", s)
    # “能按期完成吗”问的是节点结果，并非对设备到场的补充。
    s = re.sub(r"(?:还能|能否|能|是否|可以|会)(?:按期|如期|按时)(?!进场|到)", "", s)
    normal = _NORMAL.search(s)
    tail = re.sub(r"会(?:推迟|延期|晚到|延误)吗", "", _NORMAL.sub("", s))
    matches = _OFFSET.findall(tail)
    if (len(matches) + bool(normal) > 1 or re.search(r"(?:不|没|未)(?:会)?(?:晚到?|提前|延误|推迟)\d", s)
            or re.search(r"(?:晚到?|提前|推迟|迟到|延后|延迟|延误|延期)(?:了)?(?:约|超过|至少|最多)?[-+约]|\d+天(?:半|多|左右)|\d+(?:天|日)(?:或|至|到|、)\d", s)):
        return result("pending", reason="到场条件不唯一或不是确切整数。" + _TIME_HINT)
    if matches:
        word, number, _ = matches[0]
        days = int(number)
        if days > 365:
            return result("pending", reason=_TIME_HINT)
        if word in ("提前", "早到", "早"):
            days = -days
        return result("early" if days < 0 else "late" if days else "on_time", days)
    if re.search(r"提前|早到|晚到?|迟到|延误|延迟|延后|延期|推迟|工作日|小时|星期|周", tail) and not (
            normal and not re.search(r"提前|晚|迟到|推迟|延误|延期|延后", tail)):
        return result("pending", reason=_TIME_HINT)
    if normal:
        return result("on_time", 0)
    if re.search(r"(?:到位|进场|到场|到货)", s):
        return result("pending", reason=_TIME_HINT)
    if not s or re.search(r"不是|不按|并非|不用|提前|晚|推迟", q):
        return result("pending", reason=_TIME_HINT)
    return prior or result("baseline")


def arrival_text(arr, planned):
    from datetime import date, timedelta
    n = arr["offset"]
    day = (date.fromisoformat(planned) + timedelta(days=n)).isoformat() if n is not None else None
    arr.update(planned=planned, expected=day)
    if n is None:
        detail = arr["reason"] or "未指定设备到场偏差。"
        return f"{detail}仅看原计划基准，计划进场 {planned}，不认定设备已到。"
    if n < 0:
        return (f"假设设备提前 {-n} 天，{day} 到场。提前到场不等于批准提前开工，"
                f"仍受计划日期 {planned} 和交面条件限制。")
    text = f"较计划晚到 {n} 天" if n else "按计划到场"
    return f"假设设备{text}，预计 {day}。"


def targets(rows, subject, dates, old, want_other):
    """显式编号和名称优先。仅在没有新目标的短追问中沿用同一节点。"""
    text = re.sub(r"\s+", "", subject).casefold()
    name_hits, code_hits, partial = [], [], []
    for m in rows:
        name = title(m)
        aliases = {name, m["name"], name.removesuffix("节点"), name.removesuffix("完成")}
        if "边坡防护" in name or "护坡" in name:
            aliases.update(["边坡防护", "护坡"])
        if re.search(r"(?<![a-z0-9])"+re.escape(m["code"])+r"(?![a-z0-9])", subject, re.I):
            code_hits.append(m)
        for alias in aliases:
            s = re.sub(r"\s+", "", alias).casefold()
            if len(s) < 2 or (s == "开工" and "开工条件" in text):
                continue
            if s in text:
                name_hits.append((m, s))
            elif len(s) >= 3 and any(s[j:j+2] in text and s[j:j+2] not in {"完成","交接","开工","施工","节点"}
                                     for j in range(len(s)-1)):
                partial.append(m)
    names = [m for m,a in name_hits if not any(a != b and a in b for _,b in name_hits)]
    matches = {m["code"]:m for m in code_hits + names}
    codes = {m["code"].casefold() for m in rows}
    unknown = [c for c in _ID.findall(subject) if c.casefold() not in codes and c.lower() not in ("m2", "m3")]
    if unknown:
        return [], True
    if dates:
        return [m for m in list(matches.values()) or rows if m["date"] and any(
            (not y or y == m["date"][:4]) and f"{int(mo):02}-{int(d):02}" == m["date"][5:] for y, mo, d in dates)], True
    if matches:
        # 编号可区分同名节点，若点名两个目标则仍列候选。
        if len(code_hits) == 1 and code_hits[0] in names and len({m["name"] for m in names}) == 1:
            return code_hits, True
        return list(matches.values()), True
    if want_other or re.search(r"(?:换到|改问|换成|保)[一-龥]{2,10}(?:节点|里程碑)",subject) and not re.search(
            r"这个节点|该节点|本节点|保住节点|保住这个|保住该",subject):
        return [], True
    if partial:
        return list({m["code"]:m for m in partial}.values()), False
    if old:
        return [m for m in rows if m["code"] == old["milestone_code"]], False
    if re.search(r"最近|下个|下一个", subject):
        return rows[:1], True
    return [], False


def switched(subject):
    return bool(_SWITCH.search(subject) and not re.search(r"不(?:会)?影响|不(?:会)?耽误|是否影响",subject))
