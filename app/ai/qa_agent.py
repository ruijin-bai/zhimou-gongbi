"""“问工笔”项目问答智能体：两步式工具调用。

第1步：模型把自然语言问题规划为检索指令（日期范围、作业、关键词、要查的数据类型）；
第2步：系统按指令从日报/P6/预警中检索事实；
第3步：模型只依据检索到的事实作答，并用 [L12]/[W3]/[A1010] 标注出处，查不到就说查不到。
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

PROMPT_VERSION = "qa-v2-20261215"

PLAN_SYSTEM = """你是施工项目数据检索规划器。把用户问题转换为检索指令，只输出JSON：
{"date_from":"YYYY-MM-DD或空","date_to":"YYYY-MM-DD或空","activity_codes":["P6作业代码"],"keywords":["关键词"],
 "need":["logs","progress","alerts","plan"]}
今天是{today}。“上周”“本月”“最近”等请换算成具体日期。关键词取问题中的部位、工序、材料、设备、问题类型等名词。"""

ANSWER_SYSTEM = """你是施工项目助理“工笔”。只依据【检索结果】回答用户问题：
1. 每个事实后用方括号标注出处：日志[L编号]、预警[W编号]、P6作业[作业代码]、整改/问题台账[F编号]、周月报[R编号]；没有编号的事实按其行首标签标注，如[产值]、[简报]。
2. 检索结果不足以回答时，明确说“现有记录中没有找到……”，并建议需要补充什么记录，不要猜测。
3. 回答简洁，先给结论再列依据。只输出JSON：{"answer":"回答正文","refs":["L12","W3","A1010"]}"""


def plan_prompt(question: str, codes_hint: list[str]) -> str:
    hint = "，".join(codes_hint[:80])
    return f"用户问题：{question}\n可用P6作业（代码 名称）：{hint}"


def normalize_plan(data, valid_codes: set[str]) -> dict:
    if not isinstance(data, dict):
        raise ValueError("顶层不是对象")

    def d(v):
        try:
            return date.fromisoformat(str(v)[:10]).isoformat()
        except ValueError:
            return None
    need = [n for n in data.get("need") or [] if n in ("logs", "progress", "alerts", "plan")] or ["logs", "alerts"]
    return {"date_from": d(data.get("date_from") or ""), "date_to": d(data.get("date_to") or ""),
            "activity_codes": [c for c in data.get("activity_codes") or [] if c in valid_codes][:10],
            "keywords": [str(k).strip() for k in data.get("keywords") or [] if str(k).strip()][:8], "need": need}


def normalize_answer(data) -> dict:
    if not isinstance(data, dict) or not str(data.get("answer") or "").strip():
        raise ValueError("缺少answer")
    refs = data.get("refs")
    refs = [str(r).strip("[] ") for r in (refs if isinstance(refs, list) else [refs] if refs else [])]
    return {"answer": str(data["answer"]).strip(), "refs": refs}


_REF = re.compile(r"\[([A-Z]+\d+|产值|简报)\]")


def fallback_answer(text: str) -> dict:
    """降级：模型直接用自然语言作答而没按 JSON 输出时，取其正文作为回答，出处从正文里的 [L12] 等标注提取。
    看起来是被截断的 JSON 时不降级（避免把半截 JSON 展示给人）。"""
    t = re.sub(r"<think>.*?(?:</think>|$)", "", text or "", flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t).strip()
    if not t:
        raise ValueError("空输出")
    if t.startswith(("{", "[")):
        m = re.search(r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)"', t, flags=re.S)
        if not m:
            raise ValueError("看起来是不完整的JSON")
        try:
            t = json.loads('"' + m.group(1) + '"')
        except ValueError:
            raise ValueError("看起来是不完整的JSON") from None
    return {"answer": t[:1500], "refs": list(dict.fromkeys(_REF.findall(t)))[:8]}


_TAG = re.compile(r"\[([^\[\]\s]{1,16})\]")


def verify_answer(ans: dict, facts_text: str, question: str, n_facts: int) -> tuple[dict, list[str]]:
    """出口校验：出处只能是检索结果里出现过的编号（不存在的编号从出处和正文里删去）；
    正文数字必须出自检索结果或问题本身（计数类小整数 ≤ 检索条数也认）。数字对不上返回问题清单，由调用方改用规则回答。"""
    from .report_agent import number_guard   # 与报表同一套数字守卫
    known = set(_TAG.findall(facts_text))
    bad = [r for r in dict.fromkeys(ans["refs"] + _REF.findall(ans["answer"])) if r not in known]
    text = ans["answer"]
    for r in bad:
        text = text.replace(f"[{r}]", "")
    refs = [r for r in dict.fromkeys(ans["refs"] + _REF.findall(text)) if r in known]
    # 检索条数只能解释“几条/几项”等计数，不能给模型虚构的工程量、金额或滞后天数背书。
    numeric_text = re.sub(r"(?<![\d.])(\d+)(?=\s*(?:条|项|处|份|个|次))",
                          lambda m: "" if len(m[1]) < 8 and int(m[1]) <= n_facts else m[1], text)
    allowed = "\n".join([facts_text, question])
    problems = [f"出处 {r} 不在检索结果里" for r in bad]
    nums = [i["number"] for i in number_guard({"answer": numeric_text}, allowed)]
    problems += [f"数字 {n} 在记录里查不到" for n in dict.fromkeys(nums)]
    return {"answer": text.strip(), "refs": refs}, (problems if nums or (bad and not refs) else [])


def rule_answer(facts_text: str, reason: str) -> dict:
    """数字核对不过时的规则回答：不复述模型的话，只列出检索到的相关记录，点出处看原文。"""
    refs = [r for r in dict.fromkeys(re.findall(r"^\[([^\]\s]+)\]", facts_text, flags=re.M))][:6]
    if not refs:
        return {"answer": f"AI 回答未通过核对（{reason}），现有记录中也没有找到相关内容。", "refs": []}
    return {"answer": f"AI 回答未通过核对（{reason}），以下是检索到的相关记录，请点出处查看原文：" + "、".join(f"[{r}]" for r in refs), "refs": refs}


def mock_plan(question: str, acts: list[dict]) -> dict:
    today = date.today()
    df = None
    if "上周" in question:
        start = today - timedelta(days=today.weekday() + 7)
        df, dt = start.isoformat(), (start + timedelta(days=6)).isoformat()
    elif "本周" in question:
        df, dt = (today - timedelta(days=today.weekday())).isoformat(), today.isoformat()
    else:
        df, dt = (today - timedelta(days=30)).isoformat(), today.isoformat()
    if "昨天" in question or "昨日" in question:
        df = dt = (today - timedelta(days=1)).isoformat()
    elif "今天" in question or "今日" in question:
        df = dt = today.isoformat()
    elif "本月" in question:
        df = today.replace(day=1).isoformat()
    elif m := re.search(r"最近(\d{1,3})天", question):
        df = (today - timedelta(days=max(0, int(m[1])-1))).isoformat()
    codes = [a["code"] for a in acts if re.search(r"(?<![A-Za-z0-9])" + re.escape(a["code"]) + r"(?![A-Za-z0-9])", question, re.I)
             or (len(a["name"]) >= 2 and a["name"][:4] in question)]
    words = re.findall(r"桩基|桥面|墩柱|承台|路基|浇筑|钢筋|混凝土|模板|养护|防护|护栏|雨天|缺料|停工|机械|挖机|工人", question)
    return {"date_from": df, "date_to": dt, "activity_codes": codes[:5], "keywords": words[:5], "need": ["logs", "progress", "alerts", "plan"]}


def mock_answer(question: str, facts_text: str, style: str = "") -> dict:
    """离线按实际检索行摘录，不推断原因或确认状态，不把指令文本当作证据。"""
    entries = []
    for line in facts_text.splitlines():
        if m := re.match(r"^\[([^\]\s]+)\]\s*(.+)", line):
            entries.append((m[1], m[2]))
    if not entries:
        return {"answer": "（离线模拟）现有记录中没有找到相关内容。可核对作业代码、部位或事项编号后再查。", "refs": []}
    focus = question.split("\n追问：")[-1] + " " + style
    owner = bool(re.search("谁|责任人|期限|截止|何时整改", focus))

    def rank(item):
        key, text = item
        if owner and "责任人" in text:
            return 0
        if "节点" in focus and "下游节点" in text:
            return 0
        if re.search("完成|累计|多少根|工程量", focus) and "累计" in text:
            return 0
        if re.search("风险|滞后|预警", focus) and key.startswith("W"):
            return 0
        return 1

    def group(item):
        key = item[0]
        return re.sub(r"\d+$", "", key) or key

    ordered = sorted(entries, key=rank)
    # 先覆盖各专业，再用同类记录补充。按行首来源去重。
    first = {}
    for item in ordered:
        first.setdefault(group(item), item)
    requested = re.search(r"(?:只|最多|前|列|给出|限|取)\s*(?:列|说|给|显示|看|前|出)?\s*([一二三四五六1-6])\s*[项条点句]", focus)
    limit = 4
    if requested:
        digit = requested[1]
        limit = int(digit) if digit.isdigit() else "一二三四五六".index(digit) + 1
        if "依据" in focus and "结论" in focus and "只" not in focus:
            limit += 1
    if re.search("只说结论|只要结论|只给结论|一句话", focus):
        limit = 1
    chosen = list(dict.fromkeys([*first.values(), *ordered]))[:limit]
    lines = []
    for key, text in chosen:
        if key.startswith("W"):
            text = text.split(" 分析：（离线模拟）")[0]
        if owner and "责任人" in text:
            text = text.split(" 措施：")[0]
            if "，责任人" in text:
                title, due = text.split("，责任人", 1)
                text = "责任人" + due + " · " + title
        lines.append(f"{text[:310]} [{key}]")
    title = "结论" if "结论" in focus else "重点"
    answer = f"（离线模拟）{title}：{lines[0]}"
    if len(lines) > 1:
        answer += "\n依据\n" + "\n".join("· " + line for line in lines[1:])
    refs = list(dict.fromkeys(key for key, _ in chosen))
    return {"answer": answer, "refs": refs}
