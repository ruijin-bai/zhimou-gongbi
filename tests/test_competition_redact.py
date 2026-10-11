import json
import sqlite3

import pytest

from tools import competition_redact as redact


def test_text_redaction_keeps_report_dates_and_replaces_identity_money():
    s = redact.scrub_text("张三于2026-10-08填报，金额249169361.98 USD，电话13800138000，a@b.com", {"张三": "人员01"})
    assert "2026-10-08" in s and "人员01" in s
    assert all(v not in s for v in ("张三", "249169361.98", "13800138000", "a@b.com"))
    assert redact.transform({"actual": 100, "pct": 8.03, "qty": 50, "clndr_id": "12345678901"}, {}, .5) == {
        "actual": 50, "pct": 8.03, "qty": 50, "clndr_id": "12345678901"}
    assert redact.transform({"unit_price": .01}, {}, .43)["unit_price"] == pytest.approx(.0043)


def test_copy_is_sanitized_before_disk_and_source_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(redact, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "app/static").mkdir(parents=True)
    (tmp_path / "app/static/index.html").write_text("<body></body>", encoding="utf-8")
    (tmp_path / "app/main.py").write_text('cookie = "zb_token"', encoding="utf-8")
    src = tmp_path / "data/zhimou.db"
    c = sqlite3.connect(src)
    c.executescript("""CREATE TABLE projects(id INTEGER PRIMARY KEY,name TEXT,code TEXT,config_json TEXT);
        CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,username TEXT,role TEXT,company TEXT,project_id INTEGER,password_hash TEXT,email TEXT);
        CREATE TABLE p6_calendars(import_id INTEGER,clndr_id TEXT,name TEXT,UNIQUE(import_id,clndr_id));
        CREATE TABLE ai_keys(id INTEGER,label TEXT);""")
    cfg = {"output_plan": {"contract_amount": 240000000, "boq_total": 100000000, "year_plan": {"2026": 40000000}}}
    c.execute("INSERT INTO projects VALUES(3,?,?,?)", ("真实客户道路", "CHEC/NG/2025/006", json.dumps(cfg)))
    c.execute("INSERT INTO users VALUES(37,'张三','admin','admin','施工甲',3,'private-hash','private@corp.com')")
    c.executemany("INSERT INTO p6_calendars VALUES(1,?,'标准日历')", [("12345678901",), ("12345678902",)])
    c.execute("INSERT INTO ai_keys VALUES(1,'secret')")
    c.commit()
    c.close()
    before = src.read_bytes()
    out = tmp_path / "data/competition/public"
    redact.build(out)
    assert src.read_bytes() == before
    disk_copy = (out / "data/zhimou.db").read_bytes()
    assert b"private-hash" not in disk_copy and b"private@corp.com" not in disk_copy
    assert "张三".encode("utf-8") not in disk_copy
    c = sqlite3.connect(out / "data/zhimou.db")
    cfg = json.loads(c.execute("SELECT config_json FROM projects").fetchone()[0])
    assert cfg["output_plan"]["contract_amount"] == 120000000
    assert cfg["output_plan"]["year_plan"]["2026"] == 20000000
    assert c.execute("SELECT role,password_hash,email FROM users").fetchone() == ("admin", "disabled-in-competition-copy", "")
    assert c.execute("SELECT COUNT(*) FROM ai_keys").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(DISTINCT clndr_id) FROM p6_calendars").fetchone()[0] == 2
    c.close()
    assert redact.LABEL in (out / "code/app/static/index.html").read_text(encoding="utf-8")
    assert '"zb_competition_token"' in (out / "code/app/main.py").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        redact.build(tmp_path / "data/unsafe")
