"""系统管理员的“模型与额度”后台：Key 池、分线路模型、额度与用量。

密钥只能新增/删除/测试，永不回显（只显示尾号）；AI 地址与境内白名单不可在界面修改。
"""
from __future__ import annotations

import base64
import io
import re
import time
from datetime import date, timedelta

import httpx
from PIL import Image
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..config import PROVIDER_NAMES

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_settings (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_keys (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    fp TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL DEFAULT 'jiaorong',
    tail TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    lanes_json TEXT NOT NULL DEFAULT '[]',
    daily_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    daily_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown','ok','invalid')),
    status_note TEXT NOT NULL DEFAULT '',
    checked_at TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_usage (
    key_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    lane TEXT NOT NULL,
    calls INTEGER NOT NULL DEFAULT 0,
    fails INTEGER NOT NULL DEFAULT 0,
    tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (key_id, day, lane)
);
CREATE TABLE IF NOT EXISTS ai_user_usage (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    tasks INTEGER NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE INDEX IF NOT EXISTS ix_ai_runs_user_day ON ai_runs(created_by, created_at);
"""


def migrate(conn) -> None:
    from ..ai import pool
    if not any(row["name"] == "provider" for row in conn.execute("PRAGMA table_info(ai_keys)")):
        conn.execute("ALTER TABLE ai_keys ADD COLUMN provider TEXT NOT NULL DEFAULT 'jiaorong'")
    pool._cfg_cache["val"] = None
    pool.seed_from_env(conn)


class ProviderIn(BaseModel):
    provider: str


class ConfigIn(BaseModel):
    provider: str | None = None
    model_vision: str = Field("", max_length=80)
    model_core: str = Field("", max_length=80)
    model_agent: str = Field("", max_length=80)
    model_asr: str = Field("", max_length=80)
    model_admin: str = Field("", max_length=80)
    max_images: int = Field(8, ge=1, le=20)
    timeout: float = Field(180, ge=20, le=600)
    user_daily_calls: int = Field(0, ge=0, le=100000)
    paused: bool = False


class KeyIn(BaseModel):
    provider: str = "jiaorong"
    key: str = Field(repr=False)
    label: str = Field("", max_length=30)
    lanes: list[str] = []
    daily_tokens: int = Field(0, ge=0)
    total_tokens: int = Field(0, ge=0)
    daily_calls: int = Field(0, ge=0)
    note: str = Field("", max_length=100)

    @field_validator("key", mode="before")
    @classmethod
    def validate_secret(cls, value):
        # 框架默认的 422 响应会带回整个 input，密钥一律返回固定错误。
        if not isinstance(value, str) or len(value) > 200 or not re.fullmatch(r"[\x21-\x7e]{8,200}", value.strip()):
            raise HTTPException(400, "Key 格式不正确（不能含空格或中文）")
        return value.strip()


class KeyPatch(BaseModel):
    label: str | None = Field(None, max_length=30)
    enabled: bool | None = None
    lanes: list[str] | None = None
    daily_tokens: int | None = Field(None, ge=0)
    total_tokens: int | None = Field(None, ge=0)
    daily_calls: int | None = Field(None, ge=0)
    note: str | None = Field(None, max_length=100)


class LaneIn(BaseModel):
    lane: str


def _tokens_from_json(raw: str | None) -> int:
    from ..ai import pool
    from ..db import loads
    return pool.tokens_of(loads(raw, {}))


def run_list(conn, pid, run=None):
    """管理员只看核查字段。原始异常、降级正文、文件名和原单索引不下发。"""
    from ..db import all_, dumps, one
    from ..services.metric_sources import obj

    reasons = {"quota": "额度不足或无可用 Key", "paused": "调用已暂停", "rate": "接口限流",
               "format": "返回格式不合格", "timeout": "请求超时", "net": "网络异常",
               "config": "配置不可用或已切换", "bad_request": "请求被拒", "server": "服务端异常"}
    rows = all_(conn, """SELECT id, created_by, kind, provider, model, prompt_version, ok, latency_ms, created_at,
                         input_meta_json FROM ai_runs WHERE project_id=? AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT 100""", (pid, run, run))
    if not rows:
        return []
    # 问答出口还会校验数字与出处。模型返回成功不等于整条回答通过。
    from ..services.ai_trace import answer_fallbacks
    fallbacks = answer_fallbacks(conn.execute(
        "SELECT user_id,data_json FROM events WHERE project_id=? AND kind='qa.ask'", (pid,)))
    for row in rows:
        actor = row.pop("created_by")
        meta = obj(row.pop("input_meta_json"))
        period = meta.get("period")
        if type(meta.get("log_id")) is int:
            log = one(conn, "SELECT log_date FROM logs WHERE id=? AND project_id=?", (meta["log_id"], pid))
            period = [log["log_date"]] if log else []
        elif not isinstance(period, list):
            period = [meta.get("day")]
        valid = 1 <= len(period) <= 2 and all(isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)
                                               for d in period)
        calls = 0 if row["provider"] == "mock" else meta.get("http_calls")
        if type(calls) is not int or calls < 0:
            calls = None
        row.update(requests=calls, business_period=" 至 ".join(period) if valid else "",
                   degraded=bool(meta.get("degraded") or (row["kind"] == "qa.answer" and (row["id"], actor) in fallbacks)),
                   repaired=bool(meta.get("repaired")), regen=bool(meta.get("regen")),
                   background=bool(meta.get("background")),
                   error=None if row["ok"] else reasons.get(str(meta.get("error_kind")), "任务失败，具体原因未分类"))
        if run is not None and not row["ok"]:
            # 与消息消退使用相同的匹配条件。仅核查单项时查后续记录，不能由客户端指定成功编号。
            from ..services.ops_notices import issue
            linked = issue(conn, pid, row["id"])
            row["recovery"] = linked["success"] if linked else None
        row["input_meta_json"] = dumps(dict(http_calls=calls, repaired=row["repaired"],
                                            degraded=row["degraded"], regen=row["regen"]))
    return rows


def register(app) -> None:
    from .. import main as M
    from ..ai import client, pool
    from ..config import settings
    from ..db import all_, audit, dumps, loads, now_iso, one, tx

    def key_row(conn, kid: int) -> dict:
        row = one(conn, "SELECT * FROM ai_keys WHERE id=?", (kid,))
        if not row:
            raise HTTPException(404, "Key 不存在")
        return row

    def view_key(row: dict, usage: dict, now: float) -> dict:
        u = usage.get(row["id"], {"today": {"calls": 0, "fails": 0, "tokens": 0}, "total": {"calls": 0, "fails": 0, "tokens": 0}})
        spent = pool.exhausted_reason(row, u)
        cooling = max(0, int(pool._cool.get(row["id"], 0) - now))
        if not row["enabled"]:
            state, note = "off", "已停用"
        elif row["status"] == "invalid":
            state, note = "bad", row["status_note"] or "Key 无效"
        elif spent:
            state, note = "spent", spent
        elif cooling:
            state, note = "cool", f"被限流，{cooling}s 后恢复"
        elif row["status"] == "unknown":
            state, note = "unknown", row["status_note"] or "未测试"
        else:
            state, note = "ok", row["status_note"]
        return {"id": row["id"], "provider": row["provider"], "label": row["label"], "mask": f"sk-…{row['tail']}", "enabled": bool(row["enabled"]),
                "lanes": loads(row["lanes_json"], []), "daily_tokens": row["daily_tokens"], "total_tokens": row["total_tokens"],
                "daily_calls": row["daily_calls"], "status": row["status"], "state": state, "state_note": note,
                "checked_at": row["checked_at"], "note": row["note"], "usage": u,
                "has_secret": bool(pool.secret_of(row["fp"]))}

    @app.get("/api/admin/ai")
    def ai_overview(user=Depends(M.admin), conn=Depends(M.db)):
        provider = pool.current_provider()
        cfg = pool.get_config(fresh=True, provider=provider)
        usage = pool.usage_map(conn)
        now = time.monotonic()
        keys = [view_key(r, usage, now) for r in all_(conn, "SELECT * FROM ai_keys ORDER BY id")]
        tot = {"today": {"calls": 0, "fails": 0, "tokens": 0}, "total": {"calls": 0, "fails": 0, "tokens": 0}}
        for k in keys:
            for w in ("today", "total"):
                for f in ("calls", "fails", "tokens"):
                    tot[w][f] += k["usage"][w][f]
        lanes = [{"key": k, "name": v[0], "desc": v[1], "model": cfg.get(f"model_{k}", ""),
                  "keys": [x["label"] for x in keys if x["provider"] == provider and k in x["lanes"] and x["enabled"]]} for k, v in pool.LANES.items()]
        since = (date.today() - timedelta(days=13)).isoformat()
        series = {r["day"]: r for r in all_(conn, "SELECT day, SUM(calls) calls, SUM(fails) fails, SUM(tokens) tokens FROM ai_usage WHERE day>=? GROUP BY day", (since,))}
        days = [(date.today() - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
        by_day = [{"day": d, "calls": (series.get(d) or {}).get("calls", 0) or 0, "tokens": (series.get(d) or {}).get("tokens", 0) or 0,
                   "fails": (series.get(d) or {}).get("fails", 0) or 0} for d in days]
        week = (date.today() - timedelta(days=6)).isoformat()
        kinds: dict[str, dict] = {}
        for r in all_(conn, "SELECT kind, ok, tokens_json FROM ai_runs WHERE provider<>'mock' AND created_at>=? ORDER BY id DESC LIMIT 20000", (week,)):
            k = kinds.setdefault(r["kind"], {"kind": r["kind"], "lane": pool.lane_of(r["kind"]), "calls": 0, "fails": 0, "tokens": 0})
            k["calls"] += 1
            k["fails"] += 0 if r["ok"] else 1
            k["tokens"] += _tokens_from_json(r["tokens_json"])
        by_kind = sorted(kinds.values(), key=lambda x: (-x["tokens"], -x["calls"]))[:12]
        return {"provider": provider, "providers": PROVIDER_NAMES, "base_url": settings.base_for(provider),
                "host_ok": settings.ai_host_allowed(provider),
                "config": cfg, "lanes": lanes, "keys": keys, "totals": tot, "by_day": by_day, "by_kind": by_kind,
                "user_calls_today": one(conn, "SELECT COUNT(*) n FROM ai_user_usage WHERE day=?", (pool.today(),))["n"]}

    @app.put("/api/admin/ai/provider")
    def select_provider(body: ProviderIn, user=Depends(M.admin), conn=Depends(M.db)):
        if settings.ai_provider not in PROVIDER_NAMES:
            raise HTTPException(400, "当前环境已关闭外部 AI 调用")
        if body.provider not in PROVIDER_NAMES or not settings.ai_host_allowed(body.provider):
            raise HTTPException(400, "供应商或接口地址不可用")
        with tx(conn):
            rows = all_(conn, "SELECT fp FROM ai_keys WHERE provider=? AND enabled=1 AND status<>'invalid'", (body.provider,))
            if not any(pool.secret_of(row["fp"]) for row in rows):
                raise HTTPException(400, "请先添加并启用该供应商的 Key")
            conn.execute("INSERT INTO ai_settings(k, v) VALUES ('active_provider', ?) "
                         "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (body.provider,))
            audit(conn, user["id"], "ai.provider", "ai", body.provider)
        return {"ok": True, "provider": body.provider}

    @app.put("/api/admin/ai/config")
    def ai_config(body: ConfigIn, user=Depends(M.admin), conn=Depends(M.db)):
        provider = pool.current_provider()
        if body.provider and body.provider != provider:
            raise HTTPException(409, "供应商已切换，请刷新后重新配置")
        values = body.model_dump(exclude={"provider"})
        values["paused"] = 1 if body.paused else 0
        for k in ("model_vision", "model_core", "model_agent", "model_admin"):
            values[k] = values[k].strip()
            if not values[k]:
                raise HTTPException(400, "图像、日志、协同和测试线路都必须选择模型")
        values["model_asr"] = values["model_asr"].strip()
        for k in [k for k in values if k.startswith("model_")]:
            if not re.fullmatch(r"[\w.\-:/]*", values[k]):
                raise HTTPException(400, "模型名只能包含字母、数字和 . - _ : /")
        if provider == "deepseek":
            if values["model_vision"] != "deepseek-flash" or values["model_asr"] not in ("", "deepseek-asr"):
                raise HTTPException(400, "DeepSeek 照片识别请使用 deepseek-flash，语音请使用 deepseek-asr 或留空")
            if any(values[k] not in ("deepseek-flash", "deepseek-v4-pro") for k in ("model_core", "model_agent", "model_admin")):
                raise HTTPException(400, "请选择 DeepSeek Flash 或 Pro 模型")
        with tx(conn):
            pool.set_config(conn, values, provider=provider)
            audit(conn, user["id"], "ai.config", "ai", dumps({"provider": provider, **values}))
        pool._cfg_cache["val"] = None
        return {"ok": True}

    @app.get("/api/admin/ai/models")
    def ai_models(user=Depends(M.admin)):
        """DeepSeek 语音使用独立工具接口，按产品支持的协议返回选项。"""
        provider = pool.current_provider()
        if provider not in PROVIDER_NAMES:
            return {"models": [], "error": "当前环境已关闭外部 AI 调用"}
        if provider == "deepseek":
            return {"models": [{"id": "deepseek-flash", "tag": "vision"},
                               {"id": "deepseek-v4-pro", "tag": "text"},
                               {"id": "deepseek-asr", "tag": "asr"}], "error": ""}
        if not settings.ai_host_allowed(provider) or pool.paused():
            return {"models": [], "error": "接口地址不可用或管理员已暂停调用"}
        key = pool.acquire("admin", provider=provider)
        if key is None:
            return {"models": [], "error": pool.unavailable_message("admin", provider=provider)}
        try:
            client.request_budget.reserve(user["project_id"], "ai.models", key=key, lane="admin", provider=provider)
        except client.request_budget.LimitReached as exc:
            return {"models": [], "error": str(exc)}
        try:
            r = httpx.get(f"{settings.base_for(provider)}/models", headers={"Authorization": f"Bearer {key.secret}", "User-Agent": client._UA},
                          timeout=30, trust_env=settings.ai_trust_env, follow_redirects=False)
            r.raise_for_status()
            data = r.json().get("data")
            if not isinstance(data, list):
                raise ValueError("模型列表不可用")
            ids = sorted({m["id"] for m in data if isinstance(m, dict) and m.get("id")})
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            pool.record(key, "admin", False)
            return {"models": [], "error": "拉取模型清单失败，可手工输入模型名"}
        pool.record(key, "admin", True)
        def tag(i: str) -> str:
            low = i.lower()
            if any(w in low for w in ("embed", "rerank", "bge", "large-zh")):
                return "embed"
            if "vl" in low or low.endswith("v") or "glm4.5v" in low:
                return "vision"
            if any(w in low for w in ("asr", "whisper", "paraformer", "sense")):
                return "asr"
            return "text"
        return {"models": [{"id": i, "tag": tag(i)} for i in ids], "error": ""}

    @app.post("/api/admin/ai/keys")
    def key_add(body: KeyIn, user=Depends(M.admin), conn=Depends(M.db)):
        if body.key in body.label or body.key in body.note:
            raise HTTPException(400, "名称和备注中不能包含 Key")
        if body.provider not in PROVIDER_NAMES:
            raise HTTPException(400, "不支持的供应商")
        with tx(conn):
            kid = pool.add_key(conn, body.key, body.label, body.lanes, provider=body.provider,
                               daily_tokens=body.daily_tokens, total_tokens=body.total_tokens,
                               daily_calls=body.daily_calls, note=body.note)
            audit(conn, user["id"], "ai.key.add", f"key:{kid}", body.label)
        return {"ok": True, "id": kid}

    @app.put("/api/admin/ai/keys/{kid}")
    def key_patch(kid: int, body: KeyPatch, user=Depends(M.admin), conn=Depends(M.db)):
        row = key_row(conn, kid)
        sets: dict = {}
        if body.label is not None:
            sets["label"] = body.label.strip() or row["label"]
        if body.enabled is not None:
            sets["enabled"] = 1 if body.enabled else 0
            if body.enabled and row["status"] == "invalid":
                sets["status"], sets["status_note"] = "unknown", "已重新启用，待测试"
        if body.lanes is not None:
            sets["lanes_json"] = dumps([l for l in body.lanes if l in pool.LANES])
        for f in ("daily_tokens", "total_tokens", "daily_calls"):
            if getattr(body, f) is not None:
                sets[f] = getattr(body, f)
        if body.note is not None:
            sets["note"] = body.note
        if sets:
            conn.execute(f"UPDATE ai_keys SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), kid))
        pool._cool.pop(kid, None)
        audit(conn, user["id"], "ai.key.update", f"key:{kid}", dumps({k: v for k, v in sets.items()}))
        return {"ok": True}

    @app.delete("/api/admin/ai/keys/{kid}")
    def key_delete(kid: int, user=Depends(M.admin), conn=Depends(M.db)):
        with tx(conn):
            row = key_row(conn, kid)
            pool.delete_key(conn, kid)
            audit(conn, user["id"], "ai.key.delete", f"key:{kid}", row["label"])
        return {"ok": True}

    @app.post("/api/admin/ai/keys/{kid}/test")
    def key_test(kid: int, user=Depends(M.admin), conn=Depends(M.db)):
        """用这把 Key 发一条极小的请求：确认是否有效、是否被限流，并更新状态。"""
        row = key_row(conn, kid)
        secret = pool.secret_of(row["fp"])
        if not secret:
            raise HTTPException(400, "该 Key 的密钥文件缺失，请删除后重新添加")
        provider = row["provider"]
        if settings.ai_provider not in PROVIDER_NAMES or pool.paused():
            raise HTTPException(400, "已关闭或暂停外部 AI 调用，无法测试真实 Key")
        if provider not in PROVIDER_NAMES or not settings.ai_host_allowed(provider):
            raise HTTPException(400, "AI 接口地址不在境内白名单内")
        key = pool.PoolKey(row["id"], row["label"], secret, row["fp"])
        try:
            client.request_budget.reserve(user["project_id"], "ai.test", key=key, lane="admin", provider=provider)
        except client.request_budget.LimitReached as exc:
            return {"ok": False, "error": str(exc)}
        started = time.monotonic()
        try:
            r = httpx.post(f"{settings.base_for(provider)}/chat/completions", timeout=60, trust_env=settings.ai_trust_env, follow_redirects=False,
                           headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json", "User-Agent": client._UA},
                           json=client.chat_payload(provider, pool.model_for("admin", provider),
                                                    [{"role": "user", "content": "回复OK"}], 16, 0))
        except httpx.HTTPError as exc:
            pool.record(key, "admin", False)
            audit(conn, user["id"], "ai.key.test", f"key:{kid}", type(exc).__name__)
            return {"ok": False, "error": f"无法连接{PROVIDER_NAMES[provider]}：{type(exc).__name__}"}
        ms = int((time.monotonic() - started) * 1000)
        if r.status_code == 200:
            try:
                data = r.json()
                if not (data["choices"][0]["message"]["content"] or "").strip():
                    raise ValueError("空回复")
                used = pool.tokens_of(data.get("usage"))
            except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                pool.record(key, "admin", False)
                conn.execute("UPDATE ai_keys SET status=CASE WHEN status='invalid' THEN status ELSE 'unknown' END, status_note='未返回有效回复', checked_at=? WHERE id=?",
                             (now_iso(), kid))
                audit(conn, user["id"], "ai.key.test", f"key:{kid}", "invalid response")
                return {"ok": False, "error": "未返回有效回复，请检查密钥及模型权限"}
            pool.record(key, "admin", True, used)
            conn.execute("UPDATE ai_keys SET status='ok', status_note=?, checked_at=? WHERE id=?", (f"测试通过 {ms}ms", now_iso(), kid))
            pool._cool.pop(kid, None)
            audit(conn, user["id"], "ai.key.test", f"key:{kid}", "ok")
            return {"ok": True, "latency_ms": ms}
        pool.record(key, "admin", False)
        if r.status_code == 401:
            conn.execute("UPDATE ai_keys SET status='invalid', status_note='HTTP 401 Key 无效或已被回收', checked_at=? WHERE id=?", (now_iso(), kid))
        else:
            conn.execute("UPDATE ai_keys SET status=CASE WHEN status='invalid' THEN status ELSE 'unknown' END, status_note=?, checked_at=? WHERE id=?", (f"测试返回 HTTP {r.status_code}", now_iso(), kid))
        audit(conn, user["id"], "ai.key.test", f"key:{kid}", f"HTTP {r.status_code}")
        return {"ok": False, "error": f"{PROVIDER_NAMES[provider]}返回 HTTP {r.status_code}"}

    @app.post("/api/admin/ai/rebalance")
    def ai_rebalance(user=Depends(M.admin), conn=Depends(M.db)):
        """按启用的 Key 个数重新做推荐分配（图像 / 日志进度 / 协同 / 语音与测试）。"""
        pool.rebalance(conn)
        audit(conn, user["id"], "ai.rebalance", "ai")
        return {"ok": True}

    @app.post("/api/admin/ai/lane-test")
    def lane_test(body: LaneIn, user=Depends(M.admin)):
        """用该线路当前的模型和 Key 调度做一次真实调用。"""
        if body.lane not in pool.LANES or body.lane == "asr":
            raise HTTPException(400, "该线路不支持文字测试")
        if settings.ai_provider == "mock":
            return {"ok": True, "mock": True, "model": "mock", "latency_ms": 0}
        provider = pool.current_provider()
        model = pool.model_for(body.lane, provider)
        started = time.monotonic()
        try:
            content = "回复OK"
            if body.lane == "vision":
                # 用合成图测试真实的图文协议，不读取现场照片。
                buf = io.BytesIO()
                Image.new("RGB", (128, 128), "blue").save(buf, format="JPEG")
                url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                content = [{"type": "text", "text": "图片的主色是什么？只回复颜色名称。"},
                           {"type": "image_url", "image_url": {"url": url}}]
            text, usage = client._post(model, [{"role": "user", "content": content}], 16, 0, body.lane, provider=provider,
                                       project_id=user["project_id"], kind="ai.check." + body.lane)
            if not text.strip():
                return {"ok": False, "error": "模型未返回有效回复"}
        except client.AIError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "model": model, "key": usage.get("_key", ""), "latency_ms": int((time.monotonic() - started) * 1000)}
