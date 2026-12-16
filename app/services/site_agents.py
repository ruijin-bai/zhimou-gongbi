"""现场三个 Agent：安全（照片隐患+整改复核）、质量（工序质控点提醒）、数据审核（日志预审）。"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from statistics import median

from .. import roles as R
from ..ai import safety_agent
from ..ai.client import AIError, call_json, cause_of
from ..config import settings
from ..db import all_, audit, dumps, event, insert, loads, now_iso, one, tx
from . import findings, p6
from .media import capture_time, hamming
from .p6ext import norm_unit

log = logging.getLogger(__name__)


# ============================================================================ 安全 Agent

def _scan_group(conn, batch: list[dict], user_id: int | None, created: list[int]) -> int:
    """识别一组（≤4张）照片，返回失败的张数。整组因“输出无法解析/请求被拒（多为图片过大或损坏）”失败时，拆成单张再试一次，
    让一张坏图不拖累同组其他照片；网络、限流、额度、暂停类失败不拆（拆了只会更多次失败）。"""
    refs = [f"P{j + 1}" for j in range(len(batch))]
    photos = [{"ref": refs[j], "purpose": m["purpose"]} for j, m in enumerate(batch)]
    try:
        res = call_json(
            "safety.scan", system=safety_agent.SCAN_SYSTEM, user="请检查以下照片：" + "、".join(refs),
            prompt_version=safety_agent.PROMPT_VERSION, images=[str(settings.media_dir / m["ai_file"]) for m in batch],
            mock=lambda: safety_agent.mock_scan(photos), validate=lambda d: safety_agent.normalize_scan(d, refs),
            project_id=batch[0]["project_id"], user_id=user_id, max_tokens=2200, input_meta={"media": [m["id"] for m in batch]},
        )
    except AIError as exc:
        log.warning("安全识别失败（%d张，%s）: %s", len(batch), exc.kind, exc)
        if len(batch) > 1 and exc.kind in ("format", "bad_request"):
            return sum(_scan_group(conn, [m], user_id, created) for m in batch)
        for m in batch:
            conn.execute("UPDATE media SET safety_status='failed' WHERE id=?", (m["id"],))
        return len(batch)
    from . import quick
    by_ref = {p["photo"]: p for p in res.data}
    failed = 0
    try:
        with tx(conn):
            for j, m in enumerate(batch):
                # 初次及重试都在同一写事务内核对回执、标记来源，避免后台晚到重新派生作废候选。
                sub = quick.scan_source(conn, m)
                if sub and sub["status"] == "invalid":
                    conn.execute("UPDATE media SET safety_status='skipped' WHERE id=?", (m["id"],))
                    continue
                source = {}
                if sub:
                    who = " · ".join(x for x in (sub["reporter_team"], sub["reporter_name"]) if x)
                    source = {"source": "扫码", "receipt": sub["receipt"], "reporter": who, "report_note": sub["note"]}
                p = by_ref.get(refs[j])
                if p is None:  # 模型没给这张照片的结果：不能当作“无隐患”，保留失败状态以便补跑
                    conn.execute("UPDATE media SET safety_status='failed' WHERE id=?", (m["id"],))
                    failed += 1
                    continue
                conn.execute("UPDATE media SET safety_status=? WHERE id=?", ("hazard" if p["hazards"] else "clear", m["id"]))
                for k, h in enumerate(p["hazards"]):
                    fid = findings.create(
                        conn, m["project_id"], "safety", "hazard", h["severity"], f"{h['category']}：{h['desc']}",
                        {**h, **source, "scene": p.get("scene"), "media_id": m["id"], "log_id": m["log_id"]},
                        ref_type="media", ref_id=m["id"], fingerprint=f"hz:{m['id']}:{k}",
                        assignee_id=m["uploader_id"], due_days=safety_agent.DUE[h["severity"]], ai_run_id=res.run_id,
                        candidate=True)  # AI 识别的隐患先作“候选”，由安全员/安全主管确认后才进台账、派单、通知
                    if fid:
                        if sub and sub["org"] == "sub":
                            conn.execute("UPDATE findings SET assigned_company=? WHERE id=?", (sub["original_company"], fid))
                        created.append(fid)
    except Exception:  # noqa: BLE001  入库异常：照片标记失败待补跑，不影响同次其他批次
        log.exception("安全识别结果入库失败")
        for m in batch:
            conn.execute("UPDATE media SET safety_status='failed' WHERE id=?", (m["id"],))
        return len(batch)
    return failed


def safety_scan(conn, media_ids: list[int], user_id: int | None) -> dict:
    """识别照片隐患并派发整改。每次最多 4 张一组调用交融，失败的照片标记 failed，
    由安全员点“重新识别”人工重试（不自动补跑）。重复识别同一张照片不会重复派单（按指纹去重）。"""
    rows = [one(conn, "SELECT * FROM media WHERE id=?", (i,)) for i in media_ids]
    rows = [r for r in rows if r and r["purpose"] != "rectify"]
    created: list[int] = []
    failed = 0
    for i in range(0, len(rows), 4):
        failed += _scan_group(conn, rows[i:i + 4], user_id, created)
    return {"created": created, "failed": failed, "ok": len(rows) - failed}


def _ai_ready() -> bool:
    from ..ai.client import provider_status
    try:
        return bool(provider_status().get("ready"))
    except Exception:  # noqa: BLE001
        return False


def _older_than(ts: str | None, minutes: int, now: datetime) -> bool:
    try:
        t = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return True
    if t.tzinfo is None:
        t = t.astimezone()
    return now - t >= timedelta(minutes=minutes)


def after_rescan(conn, media_ids: list[int]) -> None:
    """人工重新识别成功后补齐扫码照片归类。失败只记日志。"""
    try:
        mark = ",".join("?" for _ in media_ids)
        done = {r["id"] for r in all_(conn, f"SELECT id FROM media WHERE id IN ({mark}) AND safety_status IN ('hazard','clear')", media_ids)}
        if not done:
            return
        dmark = ",".join("?" for _ in done)
        conn.execute(f"UPDATE media SET purpose='log' WHERE id IN ({dmark}) AND purpose='safety' AND substr(original_name,1,3)='扫码_'", list(done))
    except Exception:  # noqa: BLE001
        log.exception("重新识别后处理失败")


# ---------------------------------------------------------------------------- 整改复核：AI 只给建议，闭环 / 退回由人确认
# verify_json（契约见升级可行性评估 4.4）：
#   state        pending 待复核 / running 复核中 / done 已给建议 / failed 调用失败
#   suggest      resolved / not_resolved / None（AI 建议，不是确认）
#   started_at   本次 AI 复核开始时间（认领时写入，也是写回结果时的核对凭据）
#   photo_check  ok / unknown 拍摄时间未知 / uncertain 时序待核 / early 早于派单 / clock_skew 手机时间异常
#   resolved、reason、remaining、at、by 旧键保留，含义同为 AI 建议；photo_taken_at 仅 clock_skew 时记手机原拍摄时间

VERIFY_STALE_MIN = 10        # running 超过这么久视为未完成（进程重启或模型长时间无响应）
PHOTO_EARLY_MAX = timedelta(hours=24)
PHOTO_SKEW_MAX = timedelta(minutes=10)
REVERIFY_ROLES = ("safety_sup", "manager")
PHOTO_CHECK_NAME = {"unknown": "拍摄时间未知", "early": "拍摄时间早于派单，请核实", "clock_skew": "手机时间异常",
                    "uncertain": "拍摄时序待核，时间精度不足"}


class RectifyPhotoError(ValueError):
    """整改照片拍摄时间早于派单时间超过 24 小时：照片已保存，但不挂到这条整改。接口返回 422 code=photo_before_dispatch。"""
    code = "photo_before_dispatch"

    def __init__(self, msg: str, media_id: int | None):
        super().__init__(msg)
        self.media_id = media_id


class VerifyConflict(ValueError):
    """当前复核状态不允许“重新让 AI 复核”（接口返回 409）。"""


def _photo_dispatch(conn, f, *, submitted_media=None):
    """新提交看最近改派或退回重开。读旧件只取该媒体提交之前的事件，不让新轮次倒改旧轮次。"""
    target = f"finding:{f['id']}"
    before = None
    if submitted_media is not None:
        before = one(conn, """SELECT id FROM audit WHERE target=? AND action='finding.rectifying'
                        AND (detail=? OR detail LIKE ?) ORDER BY id DESC LIMIT 1""",
                     (target, f"media:{submitted_media}", f"media:{submitted_media} %"))
    changed = one(conn, """SELECT action,created_at FROM audit WHERE target=?
                      AND action IN ('finding.assign','finding.open') AND (? IS NULL OR id < ?)
                      ORDER BY id DESC LIMIT 1""", (target, before and before["id"], before and before["id"]))
    if changed:
        if submitted_media is not None and before is None:
            return None, None   # 旧件缺对应提交审计，不能凭当前改派或重开时间推定
        return changed["created_at"], changed["action"].split(".")[1]
    if f.get("confirmed_at"):
        return f["confirmed_at"], "confirm"
    return f.get("created_at"), "created"


def photo_check(f: dict, m: dict, now: datetime | None = None) -> tuple[str, None]:
    """N-8。按各自的时间精度比较，重叠时不判先后。保留原二元返回接口，不回填拍摄时间。"""
    shot = capture_time(m.get("taken_at"))
    if not shot:
        return "unknown", None
    taken, duration = shot
    upload = capture_time(m.get("uploaded_at"))
    second = timedelta(seconds=1)
    reference, accuracy = upload or ((now or datetime.now()).astimezone().replace(microsecond=0), second)
    ahead = taken - reference
    if ahead >= PHOTO_SKEW_MAX + accuracy:
        return "clock_skew", None
    if ahead + duration > PHOTO_SKEW_MAX + min(second, duration, accuracy):
        return "uncertain", None   # 既可能在容差内，也可能超出，不能假定上传或拍摄在整分
    basis = f.get("photo_dispatch_at", f.get("confirmed_at") or f.get("created_at"))
    dispatch = capture_time(basis)
    if not dispatch:
        return "uncertain", None
    dispatched, resolution = dispatch
    gap = dispatched - taken
    # 仅整个拍摄区间都早于 24 小时界线才拒绝。恰满 24 小时沿用原标记。
    if gap >= PHOTO_EARLY_MAX + duration:
        raise RectifyPhotoError(f"整改照片拍摄于 {m['taken_at']}，早于派单时间 {basis} 超过 24 小时，"
                                "不能作为本次整改照片，请现场重拍（这张照片已保存）", m.get("id"))
    if gap + resolution > PHOTO_EARLY_MAX + min(second, duration, resolution) or -resolution < gap < duration:
        return "uncertain", None
    return ("early" if gap >= duration else "ok"), None


def photo_check_label(v: dict | None) -> str:
    """同一提交在通知、待办和原单采用同一时间提示。"""
    v = v or {}
    check = v.get("photo_check")
    if check == "early":
        name = {"assign": "改派", "open": "本轮退回或重开", "created": "建单"}.get(v.get("photo_dispatch_kind"), "派单")
        extra = "超过 24 小时" if v.get("photo_outside_window") else ""
        return f"拍摄时间早于{name}{extra}，请核实"
    return PHOTO_CHECK_NAME.get(check, "")


def photo_check_view(conn, f: dict, verify: dict | None) -> dict | None:
    """仅修正本次显示。保留原结论、AI 建议和历史审批，不改媒体及 verify_json。"""
    mid = f.get("rectify_media_id")
    if not mid or not verify or f.get("agent", "safety") != "safety":
        return verify
    v = dict(verify)
    m = one(conn, """SELECT m.id,m.taken_at,m.uploaded_at FROM media m JOIN findings f
                    ON f.project_id=m.project_id
                    WHERE f.id=? AND m.id=? AND m.purpose='rectify' AND
                    (f.rectify_media_id=m.id OR EXISTS(SELECT 1 FROM audit a
                        WHERE a.action='finding.rectifying' AND a.target='finding:'||f.id
                        AND (a.detail='media:'||m.id OR a.detail LIKE 'media:'||m.id||' %')))""",
            (f["id"], mid))
    if "photo_dispatch_at" not in v:
        v["photo_dispatch_at"], v["photo_dispatch_kind"] = _photo_dispatch(conn, f, submitted_media=mid)
    original = v.get("photo_check_original") or v.get("photo_check")
    if original == "clock_skew":
        # 旧版曾将时间改成上传时刻；只认当时保留的手机值，缺少时也不能恢复为正常。
        check = "clock_skew"
    elif not m or not capture_time(m["uploaded_at"]):
        check = "unknown"
    else:
        try:
            check, _ = photo_check(v, m)
        except RectifyPhotoError:
            check = "early"
            v["photo_outside_window"] = True
    if original and original != check:
        v["photo_check_original"] = original
    v["photo_check"] = check
    v["photo_check_label"] = photo_check_label(v)
    return v


def verify_stale(v: dict | None, now: datetime | None = None) -> bool:
    """AI 复核卡在 running 超过 VERIFY_STALE_MIN 分钟：视为未完成，可人工复核或“重新让 AI 复核”。"""
    v = v or {}
    return v.get("state") == "running" and _older_than(v.get("started_at"), VERIFY_STALE_MIN, now or datetime.now().astimezone())


def verify_label(v: dict | None, status: str | None = None, now: datetime | None = None) -> str:
    """整改复核的统一文案（4.4 契约）：AI 结论只是建议，隐患闭环（status=resolved）之前不出现肯定说法。
    兼容 T-13 之前的旧记录（没有 state，只有 resolved/reason）。"""
    if not v:
        return ""
    state, suggest = v.get("state"), v.get("suggest")
    if state is None:
        suggest = "resolved" if v.get("resolved") is True else "not_resolved" if v.get("resolved") is False else None
        state = "done" if suggest else "failed"
    if status == "open":  # D-4：整改已被人退回重改（或闭环后重新打开）：这是上一次提交的 AI 建议，不再写“待安全主管确认”
        if state == "done" and suggest == "resolved":
            return "已退回重改；AI 原建议（隐患消除）已被人工否定"
        if state == "done" and suggest == "not_resolved":
            return f"已退回重改；AI 原建议：仍存在{v.get('remaining') or '原隐患'}"
        return "已退回重改"
    if state in ("pending", "running"):
        return "AI 复核未完成，可人工复核" if verify_stale(v, now) else "AI 复核中"
    if state == "failed" or not suggest:
        return "AI 复核失败，待人工复核"
    if suggest == "resolved":
        return "AI 建议：已消除" + ("" if status == "resolved" else "，待安全主管确认")
    return f"AI 建议：仍存在{v.get('remaining') or '原隐患'}"


def paren(text) -> str:
    """把一句说明放进全角括号；本身已带括号的（如离线模拟模型的理由“（离线模拟）”）不再套一层（D-5）。空的返回空串。"""
    t = str(text or "").strip()
    if not t:
        return ""
    return t if t.startswith("（") and t.endswith("）") else f"（{t}）"


def _notify_reviewers(conn, f: dict, user: dict, verify: dict) -> None:
    """整改待复核：通知本项目安全主管（提交人本人除外），消息带隐患跳转。直接写 notifications，不经过 role_views。"""
    note = photo_check_label(verify)
    body = (f"{user['name']}（{R.user_role_name(user)}）提交了整改照片。AI 复核结论仅供参考，请看前后照片确认闭环或退回。"
            + (f"注意：{note}。" if note else ""))
    for r in all_(conn, "SELECT id FROM users WHERE project_id=? AND role='safety_sup' AND active=1 AND id<>?", (f["project_id"], user["id"])):
        insert(conn, "notifications", {"project_id": f["project_id"], "user_id": r["id"], "alert_id": None, "title": f"整改待复核：{f['title'][:40]}",
                                       "body": body, "channels_json": dumps({"inapp": "sent"}), "created_at": now_iso(),
                                       "link_json": dumps({"route": "finding", "params": {"id": str(f["id"])}})})


def rectify_submit(conn, finding_id: int, user: dict, media_id: int, *, expected: str | None = None) -> dict:
    """提交整改照片（同步，不调用 AI）：校验拍摄时间 → 状态置“待复核”、verify_json 置 pending → 写审计、通知安全主管。
    返回整改单视图。拍摄时间早于派单超过 24 小时抛 RectifyPhotoError，照片留在服务器上但不挂到这条整改。"""
    f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=? AND agent='safety'", (finding_id, user["project_id"]))
    if not f:
        raise ValueError("隐患不存在")
    if R.is_sub(user["role"]):
        if not findings.in_scope(conn, user, f):
            raise ValueError("该隐患未派给你或你的单位")
    elif not R.can(user["role"], "site_safety"):
        raise ValueError("当前岗位无权提交安全整改")
    if findings.is_candidate(f):
        raise ValueError("这是 AI 候选隐患，须先由安全员或安全主管确认后再整改")
    if f["status"] not in ("open", "rejected"):
        raise ValueError("该隐患当前不需要整改")
    after = one(conn, "SELECT * FROM media WHERE id=? AND project_id=?", (media_id, user["project_id"]))
    if not after:
        raise ValueError("整改照片不存在")
    if after["purpose"] != "rectify" or after["uploader_id"] != user["id"]:
        raise ValueError("请提交本人拍摄的整改照片，不可引用原图或他人附件")
    body = loads(f["body_json"], {}) or {}
    v = {"state": "pending", "suggest": None, "started_at": None,
         "resolved": None, "reason": "", "remaining": "", "at": None, "by": "safety_agent", "body": body.get("desc")}
    now = now_iso()
    with tx(conn):
        v["photo_dispatch_at"], v["photo_dispatch_kind"] = _photo_dispatch(conn, f)
        check, _ = photo_check(v, after)
        v["photo_check"] = check
        v["photo_check_label"] = photo_check_label(v)
        if check == "clock_skew":
            v["photo_taken_at"] = after["taken_at"]
        # 同一原图用其他账号再次上传也不能用作整改。用 SHA-256 核对原图与所有历史提交。
        if one(conn, """SELECT 1 FROM media m WHERE m.project_id=? AND m.sha256=? AND
                (m.id=? OR m.id=? OR EXISTS(SELECT 1 FROM findings f WHERE f.project_id=m.project_id AND
                  (f.rectify_media_id=m.id OR (f.ref_type='media' AND f.ref_id=m.id))) OR
                  EXISTS(SELECT 1 FROM audit a WHERE a.action='finding.rectifying'
                  AND a.detail LIKE 'media:'||m.id||' %'))""",
               (f["project_id"], after["sha256"], f["ref_id"] if f["ref_type"] == "media" else None, f["rectify_media_id"])):
            raise ValueError("这张照片已经使用过，请重新拍摄整改结果")
        if not one(conn, "SELECT id FROM media WHERE id=? AND purpose='rectify'", (media_id,)):
            raise ValueError("整改照片用途已变化，请重新拍摄")
        findings.require_current(f, expected)
        cur = conn.execute("""UPDATE findings SET status='rectifying', rectify_media_id=?, verify_json=?, updated_at=?, resolved_at=NULL
                              WHERE id=? AND handling_version=? AND status IN ('open','rejected')""",
                           (media_id, dumps(v), now, finding_id, f["handling_version"]))
        if cur.rowcount != 1:  # 并发重复提交：只有第一次生效
            raise ValueError("该隐患当前不需要整改")
        audit(conn, user["id"], "finding.rectifying", f"finding:{finding_id}", f"media:{media_id} photo_check:{check}")
        _notify_reviewers(conn, f, user, v)
    return findings.visible_view(conn, user, one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


def rectify_verify(conn, finding_id: int, user_id: int | None = None) -> dict | None:
    """AI 复核：按 verify_json.state 原子认领 pending → running，调用一次 AI，结论只写进 verify_json 作建议，不改隐患状态。
    认领不到（已认领、已完成、隐患已不在待复核）返回 None，不调用 AI；写回前核对 started_at，被重新提交或“重新让 AI 复核”接管的旧结果作废。"""
    started = now_iso()
    with tx(conn):
        f = one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,))
        v = (loads(f["verify_json"], {}) or {}) if f else {}
        if not f or f["status"] != "rectifying" or v.get("state") != "pending" or not f["rectify_media_id"]:
            return None
        v.update(state="running", started_at=started)
        conn.execute("UPDATE findings SET verify_json=? WHERE id=?", (dumps(v), finding_id))
    after = one(conn, "SELECT * FROM media WHERE id=?", (f["rectify_media_id"],))
    before = one(conn, "SELECT * FROM media WHERE id=?", (f["ref_id"],)) if f["ref_type"] == "media" else None
    images = [str(settings.media_dir / m["ai_file"]) for m in (before, after) if m]
    try:
        res = call_json(
            "safety.verify", system=safety_agent.VERIFY_SYSTEM.replace("{hazard}", f["title"]),
            user="第一张：整改前；第二张：整改后。" if before else "仅有整改后照片，请判断是否仍存在原隐患。",
            prompt_version=safety_agent.PROMPT_VERSION, images=images, mock=lambda: {"resolved": True, "same_scene": True, "reason": "（离线模拟）"},
            validate=safety_agent.normalize_verify, project_id=f["project_id"], user_id=user_id, max_tokens=400,
            input_meta={"finding": finding_id})
        out = {**res.data, "state": "done", "suggest": "resolved" if res.data["resolved"] else "not_resolved"}
    except Exception as exc:  # noqa: BLE001  任何失败都落到 failed，交人工复核，不让状态卡在 running
        if not isinstance(exc, AIError):
            log.exception("整改复核失败")
        out = {"state": "failed", "suggest": None, "resolved": None, "reason": f"AI 复核失败：{exc}"[:300], "remaining": ""}
    now = now_iso()
    with tx(conn):
        cur = one(conn, "SELECT verify_json,rectify_media_id FROM findings WHERE id=?", (finding_id,))
        cv = (loads(cur["verify_json"], {}) or {}) if cur else {}
        if cv.get("state") != "running" or cv.get("started_at") != started or cur["rectify_media_id"] != f["rectify_media_id"]:
            return None
        cv.update(out, at=now, by="safety_agent")
        conn.execute("UPDATE findings SET verify_json=?, updated_at=? WHERE id=?", (dumps(cv), now, finding_id))
    return cv


def _verify_bg(finding_id: int, user_id: int | None) -> None:
    """BackgroundTasks 里执行：请求用的连接此时已关闭，另开连接。"""
    from ..db import connect
    conn = connect()
    try:
        rectify_verify(conn, finding_id, user_id)
    except Exception:  # noqa: BLE001
        log.exception("整改复核后台执行失败")
    finally:
        conn.close()


def _queue_verify(conn, finding_id: int, user_id: int, bg) -> None:
    if bg is not None:
        bg.add_task(_verify_bg, finding_id, user_id)
    else:  # 没有 bg 的调用方（脚本等）：同步复核
        rectify_verify(conn, finding_id, user_id)


def safety_rectify(conn, finding_id: int, user: dict, media_id: int, bg=None, *, expected: str | None = None) -> dict:
    """提交整改照片并安排 AI 复核。传入 FastAPI 的 BackgroundTasks 时，复核在响应发出之后执行，返回时状态为“待复核”、
    verify.state=pending；不传时同步复核。无论 AI 结论如何，状态都停在“待复核”，由安全主管确认闭环或退回。"""
    rectify_submit(conn, finding_id, user, media_id, expected=expected)
    _queue_verify(conn, finding_id, user["id"], bg)
    return findings.visible_view(conn, user, one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


def rectify_reverify(conn, finding_id: int, user: dict, bg=None) -> dict:
    """重新让 AI 复核（N-9）：只限安全主管、项目经理；只在 AI 复核失败或 running 超过 10 分钟时可用，写审计。
    这是除首次复核外唯一允许再次调用 AI 的途径。"""
    if user["role"] not in REVERIFY_ROLES:
        raise PermissionError("只有安全主管或项目经理可以重新让 AI 复核")
    with tx(conn):
        f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=? AND agent='safety'", (finding_id, user["project_id"]))
        if not f:
            raise LookupError("隐患不存在")
        v = loads(f["verify_json"], {}) or {}
        if f["status"] != "rectifying" or not (v.get("state") == "failed" or verify_stale(v)):
            raise VerifyConflict("只有待复核且 AI 复核失败、或复核超过 10 分钟未完成时，才能重新让 AI 复核")
        prev = v.get("state")
        v.update(state="pending", suggest=None, started_at=None, resolved=None, reason="", remaining="")
        conn.execute("UPDATE findings SET verify_json=?, updated_at=? WHERE id=?", (dumps(v), now_iso(), finding_id))
        audit(conn, user["id"], "finding.reverify", f"finding:{finding_id}", f"上次状态：{prev}")
    _queue_verify(conn, finding_id, user["id"], bg)
    return findings.visible_view(conn, user, one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


# ============================================================================ 质量 Agent

QC_VERSION = "qc-v2-20261006"
QC_BATCH = 5  # 每次问几个作业：批太大时输出（每作业3-5条×3个字段）会撞上 max_tokens 被截断，整批报废
QC_STAGES = ("开工前", "施工中", "完成后")

QC_SYSTEM = """你是中国港湾海外道路/港口/桥梁工程的质量工程师。为下列施工作业分别列出关键质量控制点（每个作业3-5条），覆盖开工前、施工中、完成后。
只写通用、可执行的检查项和需留存的记录（如“钢筋隐蔽验收记录”“混凝土试块留置”），不要编造规范条号和具体数值。
每条 item 不超过20字，record 不超过15字；name 必须与给定的作业名称逐字一致。
只输出JSON：{"items":[{"name":"作业名称","points":[{"stage":"开工前|施工中|完成后","item":"检查项","record":"需留存记录"}]}]}"""


def _qc_mock(names: list[str]) -> dict:
    return {"items": [{"name": n, "points": [{"stage": "开工前", "item": "（离线模拟）技术交底与材料报验", "record": "交底记录"},
                                               {"stage": "施工中", "item": "（离线模拟）工序自检", "record": "自检记录"}]} for n in names]}


def _qc_norm(data, names: list[str]) -> dict[str, list[dict]]:
    """模型输出 → {作业名: 质控点}。容忍顶层数组、{作业名: [点…]} 写法、点写成字符串、阶段写法不规范；
    作业名对不上的丢弃（不张冠李戴），一个都对不上则报错，由调用方重答/记为失败，而不是“成功但什么都没有”。"""
    if isinstance(data, list):
        data = {"items": data}
    if not isinstance(data, dict):
        raise ValueError("顶层不是对象")
    items = data.get("items")
    if not isinstance(items, list):
        if data and all(isinstance(v, list) for v in data.values()):
            items = [{"name": k, "points": v} for k, v in data.items()]
        else:
            raise ValueError("缺少items")
    out: dict[str, list[dict]] = {}
    for pos, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        n = str(it.get("name") or "").strip()
        raw = it.get("points")
        pts = []
        for p in raw if isinstance(raw, list) else []:
            if isinstance(p, str) and p.strip():
                p = {"item": p}
            if not isinstance(p, dict) or not str(p.get("item") or "").strip():
                continue
            stage = str(p.get("stage") or "").strip()
            stage = next((x for x in QC_STAGES if x[:2] in stage), "施工中")
            pts.append({"stage": stage, "item": str(p["item"]).strip(), "record": str(p.get("record") or "").strip()})
        match = n if n in names else next((x for x in names if n and (x in n or n in x)), None)
        if not n and len(items) == len(names):
            match = names[pos]  # 没写名称但条数一致：按顺序对应
        if match and pts and match not in out:
            out[match] = pts[:6]
    if not out:
        raise ValueError("没有可对应到作业名称的质控点")
    return out


def qc_points(conn, project_id: int, names: list[str], user_id: int | None) -> dict[str, list[dict]]:
    """按作业名称取质控点（按项目缓存，同名作业只问一次模型）。失败的批次记 qc.fail 事件，定时任务会限次补跑。"""
    names = list(dict.fromkeys(n for n in names if n))
    cached = {r["key"]: loads(r["value_json"]) for r in all_(conn, "SELECT key, value_json FROM knowledge WHERE project_id=? AND kind='qc'", (project_id,))}
    missing = [n for n in names if n not in cached]
    for i in range(0, len(missing), QC_BATCH):
        batch = missing[i:i + QC_BATCH]
        try:
            res = call_json("quality.checklist", system=QC_SYSTEM, user="作业：\n" + "\n".join(batch), prompt_version=QC_VERSION,
                            mock=lambda: _qc_mock(batch), validate=lambda d: _qc_norm(d, batch), project_id=project_id,
                            user_id=user_id, max_tokens=500 + 650 * len(batch), input_meta={"names": len(batch)})
        except AIError as exc:
            log.warning("质控点生成失败: %s", exc)
            event(conn, "qc.fail", project_id=project_id, value=len(batch), data={"error": str(exc)[:120]})
            continue
        for n, pts in res.data.items():
            conn.execute("INSERT OR REPLACE INTO knowledge (project_id, kind, key, value_json, ai_run_id, updated_at) VALUES (?,?,?,?,?,?)",
                         (project_id, "qc", n, dumps(pts), res.run_id, now_iso()))
            cached[n] = pts
        if len(res.data) < len(batch):  # 部分作业模型没给出：不缓存、不造数，下次补跑时再问
            event(conn, "qc.fail", project_id=project_id, value=len(batch) - len(res.data), data={"error": "部分作业未返回质控点"})
    return {n: cached[n] for n in names if n in cached}


QC_RETRY_MAX_PER_DAY = 3
QC_RETRY_GAP_MIN = 30


def retry_quality(conn, project_id: int, now: datetime | None = None) -> dict:
    """当天质控点生成失败（qc.fail）后补跑：每天最多 QC_RETRY_MAX_PER_DAY 次、间隔不少于 QC_RETRY_GAP_MIN 分钟；
    已缓存的作业不会再问模型，提醒按指纹去重，所以重复执行无副作用。"""
    now = now or datetime.now().astimezone()
    today = now.date().isoformat()
    fails = one(conn, "SELECT COUNT(*) n, MAX(created_at) last FROM events WHERE project_id=? AND kind='qc.fail' AND substr(created_at,1,10)=?", (project_id, today))
    if not fails["n"]:
        return {"tried": 0, "created": 0, "skipped": ""}
    retries = one(conn, "SELECT COUNT(*) n, MAX(created_at) last FROM events WHERE project_id=? AND kind='qc.retry' AND substr(created_at,1,10)=?", (project_id, today))
    if retries["n"] >= QC_RETRY_MAX_PER_DAY:
        return {"tried": 0, "created": 0, "skipped": "已达当日补跑上限"}
    if not _older_than(max(fails["last"], retries["last"] or ""), QC_RETRY_GAP_MIN, now):
        return {"tried": 0, "created": 0, "skipped": "间隔未到"}
    if not _ai_ready():
        return {"tried": 0, "created": 0, "skipped": "AI 暂不可用"}
    event(conn, "qc.retry", project_id=project_id, value=1)
    return {"tried": 1, "created": quality_reminders(conn, project_id)}


def quality_reminders(conn, project_id: int, day: str | None = None, user_id: int | None = None, horizon: int = 2) -> int:
    """对即将开工/正在施工的作业派发质控提醒给负责技术员。"""
    d = date.fromisoformat(day) if day else date.today()
    batch = (p6.current_import(conn, project_id) or {}).get("id")
    acts = p6.current_activities(conn, project_id)
    targets = []
    for a in acts:
        if a["act_finish"] or a["is_milestone"] or not a["early_start"]:
            continue
        es = date.fromisoformat(a["early_start"])
        if 0 <= (es - d).days <= horizon and not a["act_start"]:
            targets.append((a, "开工前"))
    targets = targets[:20]
    if not targets:
        return 0
    pts = qc_points(conn, project_id, [a["name"] for a, _ in targets], user_id)
    techs = all_(conn, "SELECT * FROM users WHERE project_id=? AND role='tech' AND active=1", (project_id,))
    n = 0
    with tx(conn):
        if not batch or (p6.current_import(conn,project_id) or {}).get("id") != batch:
            return 0
        # 旧单保持原计划批次与已办理结论。现行计划内相同开工提醒只生成一次。
        existing = {f["activity_code"] for f in all_(conn, """SELECT f.activity_code FROM findings f
                      LEFT JOIN gate_plan_basis b ON b.ref_id=f.id AND b.kind='findings' AND b.project_id=f.project_id
                      WHERE f.project_id=? AND f.kind='qc_reminder' AND f.agent='quality' AND
                      (b.import_id=? OR (b.import_id IS NULL AND (SELECT COUNT(*) FROM p6_imports WHERE project_id=f.project_id)=1))""",
                      (project_id, batch))}
        for a, stage in targets:
            if a["code"] in existing:
                continue
            items = [p for p in pts.get(a["name"], []) if p["stage"] == stage] or pts.get(a["name"], [])[:2]
            if not items:
                continue
            owner = next((t for t in techs if t["wbs_scope"] and p6.in_scope(a, t["wbs_scope"])), None)
            fid = findings.create(conn, project_id, "quality", "qc_reminder", "info",
                                  f"{a['code']} {a['name']} 计划 {a['early_start']} 开工：请完成开工前质控",
                                  {"points": items, "early_start": a["early_start"]}, activity_code=a["code"],
                                  fingerprint=f"qc:{batch}:{a['code']}:{stage}", assignee_id=owner["id"] if owner else None, due_days=horizon)
            n += 1 if fid else 0
    return n


# ============================================================================ 数据审核 Agent

DQ_SYSTEM = """你是项目部的日志审核员。系统已对一份施工日志做了规则检查，请给出预审结论：
risk=low 表示内容完整一致、可直接通过；medium 表示有需要核实的地方；high 表示存在明显矛盾、疑似重复或虚假记录。
summary 一句话说明日志质量；focus 列出审核人最该核实的1-3点（没有则空）。只输出JSON：{"risk":"low|medium|high","summary":"","focus":[""]}"""


def _dq_checks(conn, lg: dict) -> list[dict]:
    c = loads(lg["content_json"], {})
    out = [dict(x, source="规则") for x in loads(lg["checks_json"], []) if x["level"] in ("error", "warn")]

    def add(level, msg):
        out.append({"level": level, "message": msg, "source": "审核Agent"})
    if lg["period"] == "week":
        photos = all_(conn, """SELECT m.* FROM media m JOIN logs d ON d.id=m.log_id WHERE d.project_id=? AND d.author_id=? AND d.period='day'
                               AND d.unit_owner IS ? AND d.unit_role IS ? AND d.log_date BETWEEN ? AND ?""", (lg["project_id"], lg["author_id"], lg["unit_owner"], lg["unit_role"], lg["log_date"], lg["period_end"]))
    else:
        photos = all_(conn, "SELECT * FROM media WHERE log_id=?", (lg["id"],))
    own_ids = {p["log_id"] for p in photos}
    if photos:
        others = all_(conn, """SELECT m.id, m.dhash, m.log_id, l.log_date FROM media m JOIN logs l ON l.id=m.log_id
                               WHERE m.project_id=? AND m.log_id IS NOT NULL AND m.log_id<>? AND m.dhash IS NOT NULL""",
                      (lg["project_id"], lg["id"]))
        others = [o for o in others if o["log_id"] not in own_ids]
        for p in photos:
            dup = next((o for o in others if hamming(p["dhash"], o["dhash"]) <= 4), None)
            if dup:
                add("warn", f"照片与 L{dup['log_id']}（{dup['log_date']}）中的照片高度相似，疑似重复使用")
    # 同一填报人的同周期、同作业、同单位总量才可比。多行桩号不能充当多天样本。
    totals = {}
    for pr in c.get("progress", []):
        if pr.get("qty") is not None and pr.get("activity_code") and pr.get("unit"):
            key = (pr["activity_code"], norm_unit(pr["unit"]))
            totals[key] = totals.get(key, 0) + pr["qty"]
    for (code, unit), qty in totals.items():
        prior = {}
        for r in all_(conn, """SELECT lp.log_id,lp.qty,lp.unit FROM log_progress lp
                       JOIN logs l ON l.id=lp.log_id AND l.project_id=lp.project_id
                       WHERE lp.project_id=? AND l.author_id=? AND l.period=? AND l.mode='ai'
                       AND COALESCE(l.unit_company,'')=COALESCE(?,'') AND l.unit_role IS ? AND l.unit_owner IS ? AND COALESCE(l.period_end,l.log_date)<? AND lp.activity_code=?
                       AND lp.qty IS NOT NULL AND lp.voided_at IS NULL AND l.status IN ('submitted','approved')""",
                      (lg["project_id"], lg["author_id"], lg["period"], lg["unit_company"], lg["unit_role"], lg["unit_owner"], lg["log_date"], code)):
            if norm_unit(r["unit"]) == unit:
                prior[r["log_id"]] = prior.get(r["log_id"], 0) + r["qty"]
        hist = [q for q in prior.values() if q > 0]
        if len(hist) >= 3 and qty > 3 * median(hist):
            period = "周" if lg["period"] == "week" else "日"
            add("warn", f"{code} 本{period}完成 {qty:g}{unit}，超过本人历史{period}完成量中位数 {median(hist):g}{unit} 的3倍")
    if c.get("works") and not c.get("labor"):
        add("info", "记录了施工内容但没有人员投入")
    unanswered = [q for q in loads(lg["qa_json"], []) if not q.get("answer")]
    if unanswered:
        add("warn", f"AI 提出的 {len(unanswered)} 个问题未回答")
    hz = sum(one(conn, """SELECT COUNT(*) n FROM findings f WHERE f.ref_type='media' AND f.ref_id=? AND f.agent='safety'""", (p["id"],))["n"]
             for p in photos)
    if hz and not any(i.get("type") == "安全" for i in c.get("issues", [])):
        add("warn", f"安全Agent在本日志照片中发现 {hz} 项隐患，日志未记录安全问题")
    due = date.fromisoformat(lg["period_end"] or lg["log_date"]) + timedelta(days=1)
    if lg["submitted_at"] and lg["submitted_at"][:10] > due.isoformat():
        add("info", "周确认晚于下周一提交" if lg["period"] == "week" else "日志晚于次日提交")
    if lg["period"] == "week":
        from .logs import week_days
        recorded = sum(1 for d in week_days(conn, lg) if d["notes"] or
                       (d["status"] in ("submitted", "approved") and (d["summary"] or d["photos"])))
        if recorded < 3:
            imported = one(conn, """SELECT 1 FROM xlsx_imports x JOIN logs d ON d.id=x.log_id
                                     WHERE d.project_id=? AND d.author_id=? AND d.period='day' AND d.mode='ai'
                                     AND d.status IN ('submitted','approved') AND d.unit_owner IS ? AND d.unit_role IS ? AND d.log_date BETWEEN ? AND ?
                                     AND x.confirmed_at IS NOT NULL LIMIT 1""",
                           (lg["project_id"], lg["author_id"], lg["unit_owner"], lg["unit_role"], lg["log_date"], lg["period_end"]))
            source = "，含 Excel 日报" if imported and recorded else ""
            add("info", f"本周有 {recorded} 天可核对施工记录{source}，请核实本周施工天数及工程量")
    return out


def dq_summary(dq: dict | None) -> tuple[str, bool]:
    """数据审核结论的显示文字与是否由 AI 得出：AI 没跑成、按规则结论的不标“AI 发现”，旧库里带原始报错的说法改成简短说明（验收 I12）。"""
    if not dq:
        return "尚无数据审核结论", False
    s = str(dq.get("summary") or "")
    if dq.get("source") == "rule" or s.startswith("AI预审不可用"):
        return (s if dq.get("source") == "rule" else "AI 预审未完成，按规则检查结论"), False
    return s, True


def dq_review(conn, log_id: int, user_id: int | None) -> dict:
    lg = one(conn, "SELECT * FROM logs WHERE id=?", (log_id,))
    checks = _dq_checks(conn, lg)
    score = max(0, 100 - sum({"error": 30, "warn": 12, "info": 3}.get(x["level"], 0) for x in checks))
    c = loads(lg["content_json"], {})
    from .logs import summarize
    prompt = f"日志 L{lg['id']} {lg['log_date']}\n{summarize(c, 1500)}\n\n规则检查结果（{len(checks)}条）：\n" + \
             ("\n".join(f"- [{x['level']}] {x['message']}" for x in checks) or "无问题")
    mock_risk = "high" if any(x["level"] == "error" for x in checks) else ("medium" if any(x["level"] == "warn" for x in checks) else "low")
    try:
        res = call_json("dq.review", system=DQ_SYSTEM, user=prompt, prompt_version="dq-v1-20261006",
                        mock=lambda: {"risk": mock_risk, "summary": "（离线模拟）规则检查" + ("通过" if mock_risk == "low" else "发现待核实项"), "focus": [x["message"] for x in checks[:2]]},
                        validate=lambda d: {"risk": d.get("risk") if d.get("risk") in ("low", "medium", "high") else "medium",
                                            "summary": str(d.get("summary") or "")[:200], "focus": [str(x) for x in (d.get("focus") or [])][:3]},
                        project_id=lg["project_id"], user_id=user_id, max_tokens=400, input_meta={"log_id": log_id})
        ai = res.data
    except AIError as exc:
        # 原始报错只进日志，页面只写简短原因；source=rule 标明这是规则结论，待办不标“AI 发现”（验收 I12）
        log.warning("日志 L%s AI 预审失败：%s", log_id, exc)
        ai = {"risk": mock_risk, "summary": f"AI 预审未完成（{cause_of(exc)}），按规则检查结论", "focus": [], "source": "rule"}
    # 规则发现错误时 AI 不能降级为低风险
    if any(x["level"] == "error" for x in checks):
        ai["risk"] = "high"
    elif ai["risk"] == "low" and any(x["level"] == "warn" for x in checks):
        ai["risk"] = "medium"
    dq = {"score": score, **ai, "checks": checks, "at": now_iso()}
    cur = conn.execute("UPDATE logs SET dq_json=? WHERE id=? AND version=? AND status=?",
                       (dumps(dq), log_id, lg["version"], lg["status"]))
    if not cur.rowcount:  # 模型返回前已退回、重提或完成审核
        return dq
    if ai["risk"] == "high":
        findings.create(conn, lg["project_id"], "dq", "log_risk", "medium", f"日志 L{log_id}（{lg['log_date']}）数据审核未通过：{ai['summary']}",
                        {"checks": checks[:6]}, ref_type="log", ref_id=log_id, fingerprint=f"dq:{log_id}")
    return dq


def missing_logs(conn, project_id: int, day: str) -> list[dict]:
    """当天没有任何现场记录（随手记或日志）的活跃技术员。"""
    return all_(conn, """SELECT u.id, u.name FROM users u WHERE u.project_id=? AND u.role='tech' AND u.active=1
                         AND NOT EXISTS (SELECT 1 FROM notes n WHERE n.author_id=u.id AND n.unit_company=u.company AND n.unit_role=u.role AND n.note_date=?)
                         AND NOT EXISTS (SELECT 1 FROM logs l WHERE l.author_id=u.id AND l.unit_owner=u.company AND l.unit_role=u.role AND l.log_date=? AND l.mode='ai' AND l.period='day'
                                         AND (l.status IN ('submitted','approved') OR l.auto=1))""", (project_id, day, day))


def quality_from_log(conn, lg: dict) -> int:
    """日志中的质量/安全问题同步为对应 Agent 的待办（人报的问题与 AI 发现的并轨管理）。
    安全问题（D11）：14 天内已有同一问题未闭环的只并入该条（findings.merge_log_issue），不新建、不生成候选、不需要确认。"""
    c = loads(lg["content_json"], {})
    n = 0
    rs = None
    for k, i in enumerate(c.get("issues", [])):
        agent = {"质量": "quality", "安全": "safety"}.get(i.get("type"))
        if not agent:
            continue
        body = {"measure": i.get("measure"), "log_id": lg["id"]}
        if agent == "safety":
            if not one(conn, "SELECT 1 FROM findings WHERE project_id=? AND fingerprint=?", (lg["project_id"], f"rep:{lg['id']}:{k}")):
                rs = rs or findings._resolver(conn, lg["project_id"])
                if findings.merge_log_issue(conn, lg, k, i, rs):
                    continue
            cat = findings.category_of_text(i.get("desc"))
            if cat:
                body["category"] = cat
        lvl = {"高": "high", "中": "medium", "低": "low"}.get(i.get("severity"), "medium")
        fid = findings.create(conn, lg["project_id"], agent, "reported", lvl, re.sub(r"\s+", " ", i.get("desc", ""))[:120],
                              body, ref_type="log", ref_id=lg["id"],
                              activity_code=i.get("activity_code") or None, fingerprint=f"rep:{lg['id']}:{k}",
                              assignee_id=lg["author_id"], due_days=2, confirmed_by=lg["author_id"])  # 人写的日志上报：创建即视为已确认
        n += 1 if fid else 0
    return n
