"""G1。合成时序只校验记录精度、原值及人工复核路径，不能证明真实拍摄或现场结果。"""
from contextlib import closing
from datetime import datetime, timedelta

import pytest
from PIL import Image

from app import db
from app.services import media, site_agents as sa
from conftest import jpeg, login
from test_capture_front import cam
from test_offline_front import run_app
from test_rectify_review import _dispatched, _finding, _photo, _verify


DISPATCH = "2026-12-16T23:12:38+01:00"
RECEIVED = "2026-12-16T23:12:59+01:00"


@pytest.mark.parametrize(("taken", "expected"), [
    ("2026-12-16T23:12+01:00", "uncertain"),
    ("2026-12-16T23:12:38+01:00", "uncertain"),
    ("2026-12-16T23:12:38.523+01:00", "uncertain"),
    ("2026-12-16T23:12:37+01:00", "early"),
    ("2026-12-16T23:12:39+01:00", "ok"),
    ("2026-12-16T23:12:45+01:00", "ok"),
    ("2026-12-16T22:12:45Z", "ok"),
    ("2026-12-17T03:57:37+05:45", "early"),
    ("2026-12-16T18:42:45-03:30", "ok"),
    ("2026-12-15T23:12+01:00", "uncertain"),
    ("2026-12-15T23:12:38+01:00", "early"),
    ("2026-12-15T23:12:39+01:00", "early"),
    ("2026-12-16T23:22:59+01:00", "ok"),
    ("2026-12-16T23:23:00+01:00", "clock_skew"),
    ("2026-12-16", "unknown"),
    ("2026-12-16T23:12:64+01:00", "unknown"),
    ("2026-12-16T23:12garbage", "unknown"),
    ("2026-12-16T23:12:30+01:99", "unknown"),
    (None, "unknown"),
])
def test_precision_window(taken, expected):
    m = {"taken_at": taken, "uploaded_at": RECEIVED}
    # 延迟若干天重查，也只能以当次接收时间校验时钟。
    later = datetime.fromisoformat(RECEIVED) + timedelta(days=10)
    assert sa.photo_check({"confirmed_at": DISPATCH}, m, later) == (expected, None)
    assert media._taken_hint(taken, preserve_future=True) == (None if expected == "unknown" else taken)
    assert m == {"taken_at": taken, "uploaded_at": RECEIVED}


def test_legacy_local_precision_and_unknown_dispatch():
    d = datetime.fromisoformat(DISPATCH).astimezone().replace(tzinfo=None)
    local = {"taken_at": d.isoformat(timespec="minutes"), "uploaded_at": RECEIVED}
    assert sa.photo_check({"confirmed_at": DISPATCH}, local)[0] == "uncertain"
    assert sa.photo_check({}, local)[0] == "uncertain"
    # 派单本身也只有分钟，不能把其后同分钟的拍摄值判为晚于派单。
    dispatch = {"confirmed_at": "2026-12-16T23:12+01:00"}
    assert sa.photo_check(dispatch, dict(local, taken_at="2026-12-16T23:12:45+01:00"))[0] == "uncertain"
    assert sa.photo_check(dispatch, dict(local, taken_at="2026-12-16T23:13:00+01:00"))[0] == "ok"
    for shot in ("2026-12-15T23:11+01:00", "2026-12-15T23:12:37+01:00"):
        with pytest.raises(sa.RectifyPhotoError) as caught:
            sa.photo_check({"confirmed_at": DISPATCH}, dict(local, id=7, taken_at=shot))
        assert caught.value.media_id == 7 and caught.value.code == "photo_before_dispatch"


def test_exif_offset_and_camera_stamp():
    im = Image.new("RGB", (2, 2))
    exif = im.getexif()
    exif[36867] = "2026:10:17 10:11:12"
    exif[36881] = "+05:45"
    assert media._exif(im)[0] == "2026-10-17T10:11:12+05:45"
    out = cam("""
      const t = new Date(2026, 9, 17, 10, 11, 12);
      t.getTimezoneOffset = () => -345;
      const info = wmInfo(t), c = document.createElement("canvas");
      wmDraw(c.getContext("2d"), 1920, 1080, info);
      out.mark = c.g.texts.at(-1);
      out.taken = wmFile({},t,info).takenAt;
      t.getTimezoneOffset = () => 210;
      out.west = wmIso(t);
    """)
    assert out == {"mark": "2026.10.17 10:11:12", "taken": "2026-10-17T10:11:12+05:45",
                   "west": "2026-10-17T10:11:12-03:30"}


def test_offline_keeps_seconds_and_offset():
    out = run_app("""
      fetch = async () => { throw new TypeError("offline"); };
      const fd = new FormData(); fd.append("purpose", "rectify");
      addPhotos(fd,[Object.assign(new File([new Uint8Array(10)],"r.jpg",{type:"image/jpeg"}),
                 {takenAt:"2026-10-17T10:11:12+05:45"})]);
      const [m]=await POST("/api/media",fd);
      const before=(await allQ()).find(x=>x.kind==="media").taken_at;
      let sent;
      fetch = async (u,init) => { sent=init.body.get("taken_at"); return J({id:41}); };
      await qSync(true);
      return [m.taken_at,before,sent,QQ.items.length];
    """)
    assert out == ["2026-10-17T10:11:12+05:45"] * 3 + [0]


def _ok(r):
    assert r.is_success, (r.url.path, r.status_code, r.text[:250])
    return r.json()


def _edit(sql, *args):
    with closing(db.connect()) as c:
        assert c.execute(sql, args).rowcount == 1


def _edit_event(fid, action, when):
    _edit("""UPDATE audit SET created_at=? WHERE id=(SELECT MAX(id) FROM audit
              WHERE target=? AND action=?)""", when, f"finding:{fid}", "finding." + action)


def _revision(c, fid):
    return _ok(c.get(f"/api/findings/{fid}"))["revision"]


def _submit(c, fid, m):
    return _ok(c.post(f"/api/findings/{fid}/rectify",
                      json={"revision": _revision(c, fid), "media_id": m["id"]}))


def _status(c, fid, status):
    return _ok(c.post(f"/api/findings/{fid}/status", json={
        "status": status, "note": "隔离测试", "revision": _revision(c, fid)}))


def test_reopening_assignment_and_previous_round(env):
    tech, ss, fid = _dispatched(env)
    url = f"/api/findings/{fid}"
    _edit("UPDATE findings SET confirmed_at=? WHERE id=?", "2021-03-04T10:10:20+01:00", fid)
    first = _photo(tech, taken_at="2021-03-04T10:10:45+01:00")
    assert _submit(tech, fid, first)["verify"]["photo_check"] == "ok"
    _status(ss, fid, "open")
    _edit_event(fid, "open", "2021-03-04T10:11:20+01:00")
    second = _photo(tech, taken_at="2021-03-04T10:11+01:00")
    v = _submit(tech, fid, second)["verify"]
    assert v["photo_dispatch_kind"] == "open" and v["photo_check"] == "uncertain"
    _status(ss, fid, "resolved")
    _status(ss, fid, "open")
    _edit_event(fid, "open", "2021-03-04T10:12:30+01:00")
    third = _photo(tech, taken_at="2021-03-04T10:12:10+01:00")
    v = _submit(tech, fid, third)["verify"]
    assert v["photo_check"] == "early" and "重开" in v["photo_check_label"]
    _status(ss, fid, "open")
    _edit_event(fid, "open", "2021-03-04T10:13:30+01:00")
    _ok(ss.put(url+"/assignee", json={"assignee_id": env["users"]["tech2"], "revision": _revision(ss, fid)}))
    _edit_event(fid, "assign", "2021-03-04T10:14:30+01:00")
    other = login("tech2")
    new = _photo(other, taken_at="2021-03-04T10:14:28+01:00")
    v = _submit(other, fid, new)["verify"]
    assert v["photo_check"] == "early" and "改派" in v["photo_check_label"]
    # 旧回执不得改用后来的退回、重开和改派时间。只读重算不影响原件与复核建议。
    previous = {"photo_check": "early", "state": "done", "suggest": "resolved"}
    with closing(db.connect()) as c:
        f = _finding(fid)
        old = sa.photo_check_view(c, dict(f, rectify_media_id=second["id"]), previous)
        assert old["photo_check"] == "uncertain" and old["photo_dispatch_at"] == "2021-03-04T10:11:20+01:00"
        assert old["photo_check_original"] == "early" and old["suggest"] == "resolved"
        assert previous == {"photo_check": "early", "state": "done", "suggest": "resolved"}


def test_idempotent_sync_across_zone_and_skew(env):
    tech, ss, fid = _dispatched(env)
    _edit("UPDATE findings SET confirmed_at=? WHERE id=?", "2021-03-04T10:10:20+01:00", fid)
    shot = "2021-03-04T09:10:44Z"
    m = _ok(tech.post("/api/quick/sync/media", files={"file": ("late.jpg", jpeg((37, 17, 86)))},
                      data={"client_id": "test-time-photo-1", "purpose": "rectify", "taken_at": shot}))
    assert m["taken_at"] == shot
    body = {"revision": _revision(tech, fid), "finding_id": fid, "media_id": m["id"], "client_id": "test-time-action-1"}
    a = _ok(tech.post("/api/quick/sync/rectify", json=body))
    b = _ok(tech.post("/api/quick/sync/rectify", json=body))
    assert a == b and a["verify"]["photo_check"] == "ok"
    assert _ok(ss.get(f"/api/findings/{fid}"))["rectify_photo"]["taken_at"] == shot
    _status(ss, fid, "open")
    future = "2099-08-02T10:15:38+08:00"
    skewed = _photo(tech, taken_at=future)
    v = _submit(tech, fid, skewed)["verify"]
    assert v["photo_check"] == "clock_skew" and v["photo_taken_at"] == future
    with closing(db.connect()) as c:
        m = db.one(c, "SELECT taken_at,uploaded_at FROM media WHERE id=?", (skewed["id"],))
        assert m["taken_at"] == future and m["uploaded_at"] != future
        # 模拟曾经发生的时钟改记。保留旧 verify_json 的手机原值，不采用媒体表内的替代值。
        c.execute("UPDATE media SET taken_at=substr(uploaded_at,1,16) WHERE id=?", (skewed["id"],))
        assert sa.photo_check_view(c, _finding(fid), _verify(fid))["photo_taken_at"] == future



def test_legacy_replay_shows_uncertain_without_rewriting_evidence(env):
    tech, ss, fid = _dispatched(env)
    now = (datetime.now().astimezone() - timedelta(days=2)).replace(second=38, microsecond=0)
    minute = now.replace(tzinfo=None).isoformat(timespec="minutes")
    _edit("UPDATE findings SET confirmed_at=? WHERE id=?", now.isoformat(), fid)
    shot = _photo(tech, taken_at=minute)
    _edit("UPDATE media SET uploaded_at=? WHERE id=?", (now + timedelta(seconds=21)).isoformat(), shot["id"])
    payload = {"client_id": "g1-old-time", "media_id": shot["id"], "finding_id": fid, "revision": _revision(tech, fid)}
    first = _ok(tech.post("/api/quick/sync/rectify", json=payload))
    assert first["verify"]["photo_check"] == "uncertain"
    assert sa.PHOTO_CHECK_NAME["uncertain"] in _ok(ss.get("/api/notifications"))[0]["body"]
    # 还原旧版已保存的错误提示，包括提交时的缓存回执。旧版没有派单时间快照。
    def legacy(v):
        return dict({k: val for k, val in v.items() if not k.startswith("photo_")}, photo_check="early")
    with closing(db.connect()) as c:
        old = legacy(_verify(fid))
        c.execute("UPDATE findings SET verify_json=? WHERE id=?", (db.dumps(old), fid))
        event = db.one(c, "SELECT id,created_at FROM audit WHERE target=? AND action='finding.rectifying'", (f"finding:{fid}",))
        c.execute("UPDATE audit SET detail=? WHERE id=?", (f"media:{shot['id']} photo_check:early", event["id"]))
        c.execute("UPDATE notifications SET body=?,created_at=? WHERE title LIKE '整改待复核%'",
                  ("注意：拍摄时间早于派单，请核实。", event["created_at"]))
        first["verify"] = legacy(first["verify"])
        c.execute("UPDATE quick_idem SET result_json=? WHERE client_id=?", (db.dumps(first), payload["client_id"]))

    def snapshot():
        with closing(db.connect()) as c:
            return [
                db.one(c, "SELECT * FROM findings WHERE id=?", (fid,)),
                db.one(c, "SELECT * FROM media WHERE id=?", (shot["id"],)),
                db.one(c, "SELECT * FROM audit WHERE id=?", (event["id"],)),
                db.one(c, "SELECT * FROM quick_idem WHERE client_id=?", (payload["client_id"],)),
                db.one(c, "SELECT * FROM notifications WHERE title LIKE '整改待复核%'"),
            ]
    before = snapshot()
    cards = _ok(ss.get("/api/todo"))["items"]
    todo = next(x for x in cards if x["source"] == "review")
    detail = _ok(ss.get(f"/api/findings/{fid}"))
    listing = next(x for x in _ok(ss.get("/api/findings")) if x["id"] == fid)
    replay = _ok(tech.post("/api/quick/sync/rectify", json=payload))
    for v in (todo["detail"]["verify"], detail["verify"], listing["verify"], replay["verify"]):
        assert v["photo_check_original"] == "early"
        assert v["photo_check"] == "uncertain" and v["photo_check_label"] == sa.PHOTO_CHECK_NAME["uncertain"]
        assert v["photo_dispatch_at"] == now.isoformat()
    assert sa.PHOTO_CHECK_NAME["uncertain"] in todo["reason"]
    notice = _ok(ss.get("/api/notifications"))[0]["body"]
    assert "早于派单" not in notice and sa.PHOTO_CHECK_NAME["uncertain"] in notice
    assert detail["rectify_photo"]["taken_at"] == minute
    assert snapshot() == before


@pytest.mark.parametrize(("taken", "received", "late"), [
    ("2026-12-16T23:12+01:00", "2026-12-16T23:22:59+01:00", False),
    ("2026-12-16T23:12+01:00", "2026-12-16T22:23:00Z", True),
    ("2026-12-16T23:12:38+01:00", "2026-12-16T23:22:38+01:00", False),
    ("2026-12-16T23:12:38+01:00", "2026-12-16T23:22:39+01:00", True),
    ("2026-12-16T23:12:38+01:00", "2026-12-16T23:22+01:00", False),
    ("2026-12-16T23:12:38+01:00", "2026-12-16T23:23+01:00", True),
    ("2026-12-16T23:12:38+01:00", None, False),
    (None, "2026-12-16T23:23+01:00", False),
])
def test_late_upload_needs_full_interval(taken, received, late):
    row = dict(id=1, taken_at=taken, uploaded_at=received)
    assert media.public(row)["late_upload"] is late


def test_minute_upload_future_and_minute_dispatch_cutoffs():
    def check(shot):
        m = {"taken_at": shot, "uploaded_at": "2026-12-16T23:13+01:00"}
        return sa.photo_check({"confirmed_at": DISPATCH}, m)[0]
    assert check("2026-12-16T23:23:00+01:00") == "ok"
    assert check("2026-12-16T23:23:01+01:00") == "uncertain"
    assert check("2026-12-16T23:23:59+01:00") == "uncertain"
    assert check("2026-12-16T23:24:00+01:00") == "clock_skew"
    f = {"confirmed_at": "2026-12-16T23:12+01:00"}
    m = {"taken_at": "2026-12-15T23:12:38+01:00", "uploaded_at": RECEIVED}
    assert sa.photo_check(f, m)[0] == "uncertain"
    assert sa.photo_check(f, dict(m, taken_at="2026-12-15T23:12:59+01:00"))[0] == "early"

def test_original_subsecond_precision_without_inventing_fractions():
    sent = {"confirmed_at": "2026-12-16T23:12:38.510+01:00"}
    for suffix, expected in [(".509", "early"), (".510", "uncertain"), (".511", "ok"),
                             ("", "uncertain"), (".5", "uncertain")]:
        shot = "2026-12-16T22:12:38" + suffix + "Z"
        assert media._taken_hint(shot, preserve_future=True) == shot
        assert sa.photo_check(sent, {"taken_at": shot, "uploaded_at": RECEIVED})[0] == expected
