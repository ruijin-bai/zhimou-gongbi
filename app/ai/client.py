"""交融大模型调用层（OpenAI 兼容 /chat/completions）。

- 内部数据只发往白名单主机（默认仅交融 c4ai.ccccltd.cn），境外接口在代码层拒绝；
- 每次调用写 ai_runs：模型、提示词版本、输入摘要（不含图片与原文）、耗时、成败；
- 模型输出一律按 JSON 解析，解析失败自动要求模型重写一次，仍失败则明确报错，绝不伪造结果；
- mock 仅用于离线开发与自动测试，界面会显著标注，记录 provider=mock。
"""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

from ..config import settings
from ..db import connect, dumps, insert, now_iso
from . import pool

# 交融安全规则会拦截无浏览器 UA 的脚本请求（交融对接文档要求）
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


class AIError(RuntimeError):
    """模型不可用、被拒、超时或输出无法解析。信息可展示给用户，不含密钥与原文。"""


@dataclass
class AIResult:
    data: Any
    run_id: int
    provider: str
    model: str
    latency_ms: int


def provider_status() -> dict:
    if settings.ai_provider == "mock":
        return {"provider": "mock", "ready": True, "label": "离线模拟模型（仅开发测试，不可用于正式成果）",
                "vision_model": "mock", "text_model": "mock", "asr": True}
    conn = connect()
    try:
        total = conn.execute("SELECT COUNT(*) n FROM ai_keys").fetchone()["n"]
        usable = conn.execute("SELECT COUNT(*) n FROM ai_keys WHERE enabled=1 AND status<>'invalid'").fetchone()["n"]
    except Exception:  # noqa: BLE001
        total = usable = 0
    finally:
        conn.close()
    has_key = usable > 0 if total else bool(settings.ai_api_key)
    ready = has_key and settings.ai_host_allowed() and not pool.paused()
    reason = ""
    if pool.paused():
        reason = "管理员已暂停 AI 调用"
    elif not has_key:
        reason = "没有可用的交融 API Key" if total else "未配置交融 API Key（ZB_AI_API_KEY）"
    elif not settings.ai_host_allowed():
        reason = "AI 地址不在境内白名单，已拒绝"
    return {"provider": "jiaorong", "ready": ready, "reason": reason, "label": "中国交建交融大模型",
            "vision_model": pool.model_for("vision"), "text_model": pool.model_for("core"), "asr": bool(pool.model_for("asr")),
            "keys": {"total": total, "usable": usable}}


def extract_json(text: str) -> Any:
    """容忍 ```json 包裹、前后说明文字与 <think> 段，提取第一个完整 JSON 对象。"""
    if text is None:
        raise ValueError("空输出")
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.S)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("输出中没有 JSON 对象")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start:i + 1])
    raise ValueError("JSON 对象不完整")


def _image_part(path: str) -> dict:
    with open(path, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def _post(model: str, messages: list[dict], max_tokens: int, temperature: float, lane: str = "core") -> tuple[str, dict]:
    if not settings.ai_host_allowed():
        raise AIError("AI 接口地址不在境内白名单内：按公司规定禁止将内部数据发往境外接口")
    if pool.paused():
        raise AIError("管理员已暂停 AI 调用")
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "stream": False}
    timeout = httpx.Timeout(pool.timeout(), connect=20.0)
    tried: list[int] = []
    while True:
        key = pool.acquire(lane, tuple(tried))
        if key is None:
            raise AIError(pool.unavailable_message(lane))
        tried.append(key.id)
        try:
            with httpx.Client(timeout=timeout, trust_env=settings.ai_trust_env, follow_redirects=False) as client:
                resp = client.post(
                    f"{settings.ai_base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {key.secret}", "Content-Type": "application/json", "User-Agent": _UA},
                    json=payload,
                )
        except httpx.TimeoutException:
            pool.record(key, lane, False)
            raise AIError("交融模型响应超时，请稍后重试或减少照片数量") from None
        except httpx.HTTPError as exc:
            pool.record(key, lane, False)
            raise AIError(f"无法连接交融模型：{type(exc).__name__}") from None
        code = resp.status_code
        if code == 401:  # Key 失效：停止调度该 Key，等管理员在后台重测
            pool.record(key, lane, False)
            pool.mark_status(key, "invalid", "HTTP 401 Key 无效或已被回收")
            continue
        if code in (402, 403, 429):  # 额度/限流：冷却一会儿，换下一个 Key
            pool.record(key, lane, False)
            pool.cool(key, 300 if code == 402 else 120 if code == 403 else 60)
            continue
        if code != 200:
            pool.record(key, lane, False)
            raise AIError(f"交融模型返回 HTTP {code}：{resp.text[:200].replace(key.secret, '***')}")
        try:
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            pool.record(key, lane, False)
            raise AIError("交融模型响应格式异常") from None
        if isinstance(content, list):  # 部分兼容接口返回分段内容
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        usage = dict(body.get("usage") or {})
        pool.record(key, lane, True, pool.tokens_of(usage))
        usage["_key"] = key.label
        return content or "", usage


def _user_cap_check(user_id: int | None) -> None:
    cap = int(pool.get_config().get("user_daily_calls") or 0)
    if not cap or user_id is None:
        return
    conn = connect()
    try:
        role = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        if role and role["role"] == "admin":
            return
        if pool.user_calls_today(conn, user_id) >= cap:
            raise AIError(f"今日 AI 调用已达个人上限（{cap} 次），明天自动恢复，或联系管理员调整")
    finally:
        conn.close()


def call_json(
    kind: str,
    *,
    system: str,
    user: str,
    prompt_version: str,
    images: list[str] | None = None,
    mock: Callable[[], Any],
    validate: Callable[[Any], Any] | None = None,
    project_id: int | None = None,
    user_id: int | None = None,
    input_meta: dict | None = None,
    max_tokens: int = 3000,
    temperature: float = 0.2,
) -> AIResult:
    """调用模型并返回解析/校验后的 JSON。images 为已压缩的本地 JPEG 路径。"""
    images = images or []
    provider = settings.ai_provider
    lane = pool.lane_of(kind, bool(images))
    model = "mock" if provider == "mock" else pool.model_for(lane)
    meta = dict(input_meta or {})
    meta.update({"image_count": len(images), "prompt_chars": len(system) + len(user), "lane": lane})
    started = time.monotonic()
    output_text: str | None = None
    usage: dict = {}
    error: str | None = None
    data: Any = None
    try:
        if provider == "mock":
            data = mock()
            output_text = json.dumps(data, ensure_ascii=False)
        else:
            _user_cap_check(user_id)
            if images:
                # 与此前已实测通过的交融多模态请求保持同一形态：单条 user 消息，文字在前、图片在后
                content = [{"type": "text", "text": f"{system}\n\n{user}"}] + [_image_part(p) for p in images]
                messages = [{"role": "user", "content": content}]
            else:
                messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            output_text, usage = _post(model, messages, max_tokens, temperature, lane)
            try:
                data = extract_json(output_text)
                if validate:
                    data = validate(data)
            except (ValueError, TypeError, KeyError) as first:
                # 只重试一次：要求模型按原约定改写为合法 JSON（不再发送图片，避免重复传输）
                repair = [
                    {"role": "system", "content": "你是JSON修复器。只输出一个合法JSON对象，不要任何解释。"},
                    {"role": "user", "content": f"以下输出不符合要求（{first}）。请按原始要求修正为合法JSON：\n{output_text[:12000]}"},
                ]
                output_text, usage2 = _post(pool.model_for("core"), repair, max_tokens, 0.0, "core" if lane == "vision" else lane)
                usage = {"first": usage, "repair": usage2}
                data = extract_json(output_text)
                if validate:
                    data = validate(data)
        if validate and provider == "mock":
            data = validate(data)
    except AIError as exc:
        error = str(exc)
    except (ValueError, TypeError, KeyError) as exc:
        error = f"模型输出无法解析为约定结构：{exc}"
    latency = int((time.monotonic() - started) * 1000)
    conn = connect()
    try:
        run_id = insert(conn, "ai_runs", {
            "project_id": project_id, "kind": kind, "provider": provider, "model": model,
            "prompt_version": prompt_version, "input_meta_json": dumps(meta),
            "output_text": (output_text or "")[:60000], "ok": 0 if error else 1, "latency_ms": latency,
            "tokens_json": dumps(usage), "error": error, "created_by": user_id, "created_at": now_iso(),
        })
    finally:
        conn.close()
    if error:
        raise AIError(error)
    return AIResult(data=data, run_id=run_id, provider=provider, model=model, latency_ms=latency)


def transcribe(path: str, filename: str, *, project_id: int | None, user_id: int | None) -> AIResult:
    """语音转写：调用交融 OpenAI 兼容 /audio/transcriptions（语音模型在“模型与额度”或 ZB_AI_ASR_MODEL 配置）。"""
    provider = settings.ai_provider
    started = time.monotonic()
    text, error = None, None
    asr_model = pool.model_for("asr") if provider != "mock" else ""
    model = "mock" if provider == "mock" else asr_model
    usage: dict = {}
    try:
        if provider == "mock":
            text = "（离线模拟转写）3#墩桩基施工今天完成2根桩，累计完成82%。明天继续桩基施工"
        else:
            if not asr_model:
                raise AIError("未配置交融语音识别模型，请管理员在“模型与额度”中设置，或先用手机输入法的语音输入")
            if not settings.ai_host_allowed():
                raise AIError("AI 接口地址不在境内白名单内")
            if pool.paused():
                raise AIError("管理员已暂停 AI 调用")
            _user_cap_check(user_id)
            key = pool.acquire("asr")
            if key is None:
                raise AIError(pool.unavailable_message("asr"))
            with open(path, "rb") as fh, httpx.Client(timeout=httpx.Timeout(pool.timeout(), connect=20.0), trust_env=settings.ai_trust_env) as c:
                resp = c.post(f"{settings.ai_base_url}/audio/transcriptions",
                              headers={"Authorization": f"Bearer {key.secret}", "User-Agent": _UA},
                              data={"model": asr_model, "language": "zh", "response_format": "json"},
                              files={"file": (filename, fh, "application/octet-stream")})
            if resp.status_code != 200:
                pool.record(key, "asr", False)
                if resp.status_code == 401:
                    pool.mark_status(key, "invalid", "HTTP 401 Key 无效或已被回收")
                elif resp.status_code in (402, 403, 429):
                    pool.cool(key, 60)
                raise AIError(f"语音识别返回 HTTP {resp.status_code}")
            pool.record(key, "asr", True)
            usage = {"_key": key.label}
            text = (resp.json() or {}).get("text", "").strip()
            if not text:
                raise AIError("语音识别结果为空")
    except AIError as exc:
        error = str(exc)
    except (httpx.HTTPError, ValueError) as exc:
        error = f"语音识别失败：{type(exc).__name__}"
    latency = int((time.monotonic() - started) * 1000)
    conn = connect()
    try:
        run_id = insert(conn, "ai_runs", {"project_id": project_id, "kind": "asr", "provider": provider, "model": model or "",
                                          "prompt_version": "asr", "input_meta_json": dumps({"file": filename[-40:], "lane": "asr"}),
                                          "output_text": (text or "")[:4000], "ok": 0 if error else 1, "latency_ms": latency,
                                          "tokens_json": dumps(usage), "error": error, "created_by": user_id, "created_at": now_iso()})
    finally:
        conn.close()
    if error:
        raise AIError(error)
    return AIResult(data=text, run_id=run_id, provider=provider, model=model, latency_ms=latency)
