"""安全Agent：照片隐患识别与整改复核。照片识别安全问题比识别工程量可靠，是照片的主要用途。"""
from __future__ import annotations

PROMPT_VERSION = "safety-v1-20261006"

CATEGORIES = ("个人防护", "临边洞口", "高处作业", "起重吊装", "基坑边坡", "临时用电", "机械车辆", "脚手架模板", "消防动火", "文明施工", "其他")

SCAN_SYSTEM = """你是中国港湾海外工程项目的专职安全工程师，正在审阅现场照片。请逐张检查明显可见的安全隐患，类别限于：
个人防护（安全帽、反光衣、安全带、防护鞋）、临边洞口、高处作业、起重吊装、基坑边坡、临时用电、机械车辆、脚手架模板、消防动火、文明施工、其他。
规则：
1. 只报告画面中清楚可见的隐患；看不清、被遮挡或无法判断的不报告，不要推测画面外的情况。
2. severity：高=可能立即导致伤亡（如吊物下站人、临边无防护、未系安全带高处作业）；中=明显违规但无即时危险；低=文明施工、标识类问题。
3. measure 写可立即执行的整改措施；basis 写通用安全要求（如“高处作业须系挂安全带”），不要编造具体规范条号。
4. 某张照片无隐患则 hazards 为空数组。
只输出JSON：{"photos":[{"photo":"P1","scene":"场景简述(15字内)","hazards":[{"category":"类别","desc":"隐患描述","severity":"高|中|低","measure":"整改措施","basis":"安全要求"}]}]}"""

VERIFY_SYSTEM = """你是安全工程师，复核隐患整改。第一张图是整改前，第二张图是整改后。原隐患：{hazard}
判断整改后照片是否已消除该隐患（同一位置/对象），看不清或不是同一场景要如实说明。
只输出JSON：{"resolved":true或false,"same_scene":true或false,"reason":"判断依据","remaining":"仍存在的问题，无则空"}"""

SEV = {"高": "high", "中": "medium", "低": "low"}
DUE = {"high": 0, "medium": 2, "low": 6}


def normalize_scan(data, refs: list[str]) -> list[dict]:
    if not isinstance(data, dict) or not isinstance(data.get("photos"), list):
        raise ValueError("缺少photos数组")
    out = []
    for p in data["photos"]:
        if not isinstance(p, dict):
            continue
        ref = str(p.get("photo") or "").upper()
        if ref not in refs:
            continue
        hz = []
        for h in p.get("hazards") or []:
            if not isinstance(h, dict) or not str(h.get("desc") or "").strip():
                continue
            cat = str(h.get("category") or "其他")
            hz.append({"category": cat if cat in CATEGORIES else "其他", "desc": str(h["desc"]).strip()[:200],
                       "severity": SEV.get(str(h.get("severity")), "medium"), "measure": str(h.get("measure") or "").strip()[:200],
                       "basis": str(h.get("basis") or "").strip()[:120]})
        out.append({"photo": ref, "scene": str(p.get("scene") or "")[:40], "hazards": hz})
    return out


def normalize_verify(data) -> dict:
    if not isinstance(data, dict) or "resolved" not in data:
        raise ValueError("缺少resolved")
    return {"resolved": bool(data.get("resolved")) and data.get("same_scene", True) is not False,
            "same_scene": data.get("same_scene", True) is not False, "reason": str(data.get("reason") or "")[:300],
            "remaining": str(data.get("remaining") or "")[:200]}


def mock_scan(photos: list[dict]) -> dict:
    out = []
    for p in photos:
        hz = []
        if p.get("purpose") == "safety":
            hz.append({"category": "个人防护", "desc": "（离线模拟）作业人员未佩戴安全帽", "severity": "中",
                       "measure": "立即佩戴安全帽，班前教育", "basis": "进入施工现场必须佩戴安全帽"})
        out.append({"photo": p["ref"], "scene": "（离线模拟）", "hazards": hz})
    return {"photos": out}
