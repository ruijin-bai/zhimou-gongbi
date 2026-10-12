"""安全主管首页 · 安全态势三窗（RJ 10-11）：尼日利亚公共安全风险地图、安全无事故天数、国内外重大风险警示。

三项都是人维护的数据，存在项目 config_json 的 safety_watch 键下，不接外部新闻源、不由模型生成：
- 风险地图：各州风险等级 1–4（参照出行安全建议的四级），系统内置一份初值并写明来源与“需核对”，安全主管、项目经理可改；
- 无事故天数：从“最近一次事故日期”算到今天；没录日期就显示未设置，不默认从开工日算；
- 重大风险警示：安全主管、项目经理逐条添加（国内 / 国外、等级、来源、日期），可删除。
"""
from datetime import date

EDITORS = {"safety_sup", "manager"}

# 36 州 + 联邦首都区的方格地图位置（列, 行），大致按地理方位排；不是精确边界
TILES = {
    "Sokoto": (1, 0), "Zamfara": (2, 0), "Katsina": (3, 0), "Kano": (4, 0), "Jigawa": (5, 0), "Yobe": (6, 0), "Borno": (7, 0),
    "Kebbi": (1, 1), "Niger": (2, 1), "Kaduna": (3, 1), "Bauchi": (4, 1), "Gombe": (5, 1), "Adamawa": (6, 1),
    "Kwara": (1, 2), "FCT": (2, 2), "Nasarawa": (3, 2), "Plateau": (4, 2), "Taraba": (5, 2),
    "Oyo": (0, 3), "Osun": (1, 3), "Ekiti": (2, 3), "Kogi": (3, 3), "Benue": (4, 3),
    "Ogun": (0, 4), "Ondo": (1, 4), "Edo": (2, 4), "Enugu": (3, 4), "Ebonyi": (4, 4), "Cross River": (5, 4),
    "Lagos": (0, 5), "Delta": (1, 5), "Anambra": (2, 5), "Imo": (3, 5), "Abia": (4, 5), "Akwa Ibom": (5, 5),
    "Bayelsa": (1, 6), "Rivers": (2, 6),
}
ZH = {"Sokoto": "索科托", "Zamfara": "赞法拉", "Katsina": "卡齐纳", "Kano": "卡诺", "Jigawa": "吉加瓦", "Yobe": "约贝", "Borno": "博尔诺",
      "Kebbi": "凯比", "Niger": "尼日尔", "Kaduna": "卡杜纳", "Bauchi": "包奇", "Gombe": "贡贝", "Adamawa": "阿达马瓦",
      "Kwara": "夸拉", "FCT": "联邦首都区", "Nasarawa": "纳萨拉瓦", "Plateau": "高原", "Taraba": "塔拉巴",
      "Oyo": "奥约", "Osun": "奥孙", "Ekiti": "埃基蒂", "Kogi": "科吉", "Benue": "贝努埃",
      "Ogun": "奥贡", "Ondo": "翁多", "Edo": "埃多", "Enugu": "埃努古", "Ebonyi": "埃邦伊", "Cross River": "克里斯河",
      "Lagos": "拉各斯", "Delta": "三角洲", "Anambra": "阿南布拉", "Imo": "伊莫", "Abia": "阿比亚", "Akwa Ibom": "阿夸伊博姆",
      "Bayelsa": "巴耶尔萨", "Rivers": "河流"}
# 风险等级（RJ 10-11 起三级，与项目安保清单一致）：1 低风险地区（公司定义）/ 2 高风险地区（橙色风险）/ 3 极高风险地区（红色风险）
# 初值按 RJ 2026-10-12 提供的项目安保清单标注；地图边界见 static/brand/ng_states.json（geoBoundaries，CC BY 4.0）
_LOW = {"Sokoto", "Kebbi", "Katsina", "Jigawa", "Kwara", "Oyo", "Gombe", "FCT"}
_RED = {"Zamfara", "Niger", "Kaduna", "Yobe", "Borno", "Adamawa", "Osun", "Ogun"}
SCHEME = 3
DEFAULT_MAP = {"source": "项目安保风险清单（RJ 提供，2026 年 10 月）", "as_of": "", "scheme": SCHEME,
               "states": {k: (1 if k in _LOW else 3 if k in _RED else 2) for k in TILES}}
LEVELS = {1: "低风险地区（公司定义）", 2: "高风险地区（橙色风险）", 3: "极高风险地区（红色风险）"}


def _cfg(conn, pid: int) -> dict:
    from ..db import loads, one
    return loads((one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,)) or {}).get("config_json"), {})


def _save(conn, pid: int, sw: dict) -> None:
    from ..db import dumps
    cfg = _cfg(conn, pid)
    cfg["safety_watch"] = sw
    conn.execute("UPDATE projects SET config_json=? WHERE id=?", (dumps(cfg), pid))


def board(conn, user: dict) -> dict:
    sw = _cfg(conn, user["project_id"]).get("safety_watch") or {}
    last = sw.get("last_accident")
    days = (date.today() - date.fromisoformat(last)).days if last else None
    rmap = sw.get("risk_map") if (sw.get("risk_map") or {}).get("scheme") == SCHEME else DEFAULT_MAP   # 旧的四级标注不再沿用
    states = [{"key": k, "name": ZH[k], "col": c, "row": r, "level": int(rmap["states"].get(k, 2)), "project": k == "Lagos"}
              for k, (c, r) in TILES.items()]
    return {"no_accident": {"last": last, "days": days, "note": sw.get("accident_note", "")},
            "risk_map": {"source": rmap.get("source", ""), "as_of": rmap.get("as_of", ""), "default": rmap is DEFAULT_MAP, "states": states},
            "levels": LEVELS, "alerts": sorted(sw.get("alerts") or [], key=lambda a: a.get("date", ""), reverse=True),
            "can_edit": user["role"] in EDITORS}


def register(app) -> None:
    import uuid

    from fastapi import Depends, HTTPException
    from pydantic import BaseModel, Field

    from .. import main as M

    def reader(user=Depends(M.current_user)):
        from .. import roles as R
        if R.is_sub(user["role"]) or user["role"] == "admin":
            raise HTTPException(403, "安全态势只给港湾岗位")
        return user

    def editor(user=Depends(reader)):
        if user["role"] not in EDITORS:
            raise HTTPException(403, "只有安全主管、项目经理可以修改")
        return user

    class AccidentIn(BaseModel):
        last: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
        note: str = Field("", max_length=120)

    class MapIn(BaseModel):
        states: dict[str, int]
        source: str = Field("", max_length=120)
        as_of: str = Field("", max_length=20)

    class AlertIn(BaseModel):
        scope: str = Field(pattern="^(国内|国外)$")
        level: str = Field(pattern="^(红|橙|黄)$")
        title: str = Field(min_length=2, max_length=80)
        detail: str = Field("", max_length=300)
        source: str = Field("", max_length=80)
        date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    def sw_of(conn, user):
        return _cfg(conn, user["project_id"]).get("safety_watch") or {}

    @app.get("/api/safety/watch")
    def watch(user=Depends(reader), conn=Depends(M.db)):
        return board(conn, user)

    @app.put("/api/safety/watch/accident")
    def set_accident(body: AccidentIn, user=Depends(editor), conn=Depends(M.db)):
        if body.last and date.fromisoformat(body.last) > date.today():
            raise HTTPException(400, "事故日期不能晚于今天")
        sw = sw_of(conn, user); sw["last_accident"] = body.last; sw["accident_note"] = body.note.strip()
        _save(conn, user["project_id"], sw)
        return board(conn, user)

    @app.put("/api/safety/watch/map")
    def set_map(body: MapIn, user=Depends(editor), conn=Depends(M.db)):
        bad = [k for k, v in body.states.items() if k not in TILES or v not in LEVELS]
        if bad:
            raise HTTPException(400, "州名或等级不正确：" + "、".join(bad[:5]))
        sw = sw_of(conn, user)
        cur = sw.get("risk_map") if (sw.get("risk_map") or {}).get("scheme") == SCHEME else DEFAULT_MAP
        sw["risk_map"] = {"states": {**cur["states"], **body.states}, "source": body.source.strip() or "安全主管维护", "as_of": body.as_of.strip() or date.today().isoformat(), "scheme": SCHEME}
        _save(conn, user["project_id"], sw)
        return board(conn, user)

    @app.post("/api/safety/watch/alerts")
    def add_alert(body: AlertIn, user=Depends(editor), conn=Depends(M.db)):
        sw = sw_of(conn, user)
        items = sw.get("alerts") or []
        if len(items) >= 50:
            raise HTTPException(400, "最多保留 50 条，请先删除过期的")
        items.append({"id": uuid.uuid4().hex[:10], **body.model_dump(), "by": user.get("name") or ""})
        sw["alerts"] = items
        _save(conn, user["project_id"], sw)
        return board(conn, user)

    @app.delete("/api/safety/watch/alerts/{aid}")
    def del_alert(aid: str, user=Depends(editor), conn=Depends(M.db)):
        sw = sw_of(conn, user)
        sw["alerts"] = [a for a in sw.get("alerts") or [] if a.get("id") != aid]
        _save(conn, user["project_id"], sw)
        return board(conn, user)
