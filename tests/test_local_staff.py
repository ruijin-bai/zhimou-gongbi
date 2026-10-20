"""属地员工（港湾现场技术员）：技术员岗位 + local 标记，界面英文，单位默认“中国港湾（属地员工）”。"""
import sqlite3
import tempfile
from pathlib import Path

from app import db as dbmod
from app import roles as R
from conftest import login

ROOT = Path(__file__).resolve().parent.parent


def _new(admin, **kw):
    body = {"username": "ade", "name": "Adebayo", "role": "tech", "local": True, "password": "secret123", "wbs_scope": "路基", "email": "", "company": ""}
    body.update(kw)
    return admin.post("/api/users", json=body)


def test_create_local_staff_account(env):
    admin = login("admin")
    r = _new(admin)
    assert r.status_code == 200, r.text
    u = r.json()
    assert u["role"] == "tech" and u["local"] is True and u["lang"] == "en"
    assert u["role_name"] == R.LOCAL_NAME == "属地员工"
    assert u["company"] == R.LOCAL_COMPANY                           # 单位留空时默认“中国港湾（属地员工）”
    listed = {x["username"]: x for x in admin.get("/api/users").json()}
    assert listed["ade"]["role_name"] == "属地员工" and listed["ade"]["local"] is True
    assert listed["tech1"]["role_name"] == "技术员" and listed["tech1"]["local"] is False and listed["tech1"]["lang"] == "zh"


def test_local_flag_only_for_technician(env):
    admin = login("admin")
    u = _new(admin, username="eng9", role="eng_sup").json()        # 非技术员带 local 也不生效
    assert u["local"] is False and u["role_name"] == "工程主管"


def test_local_staff_edit_toggle(env):
    admin = login("admin")
    u = _new(admin).json()
    body = {"username": "ade", "name": "Adebayo", "role": "tech", "local": False, "password": "", "wbs_scope": "路基", "email": "", "company": "某劳务公司", "active": True}
    v = admin.put(f"/api/users/{u['id']}", json=body).json()
    assert v["local"] is False and v["role_name"] == "技术员" and v["company"] == "某劳务公司"
    v = admin.put(f"/api/users/{u['id']}", json={**body, "local": True, "company": ""}).json()
    assert v["local"] is True and v["company"] == R.LOCAL_COMPANY


def test_local_staff_works_as_technician(env):
    _new(login("admin"))
    c = login("ade")
    me = c.get("/api/me").json()
    assert me["user"]["local"] is True and me["user"]["lang"] == "en" and me["home"] == "home"
    r = c.post("/api/notes", json={"text": "CH2+100 subgrade sand filling, 32 trucks"})   # 英文随手记照常保存
    assert r.status_code == 200, r.text
    assert c.get("/api/todo").status_code == 200
    assert c.get("/api/users").status_code == 403                    # 权限与技术员相同，看不到账号表


def test_migration_adds_local_column():
    p = Path(tempfile.mkdtemp(prefix="zb_local_")) / "old.db"
    conn = sqlite3.connect(p)
    conn.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, name TEXT NOT NULL, role TEXT NOT NULL,
        password_hash TEXT NOT NULL, project_id INTEGER, wbs_scope TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '',
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, company TEXT NOT NULL DEFAULT '');
        INSERT INTO users (username, name, role, password_hash, created_at) VALUES ('t', 'T', 'tech', 'x', '2026-01-01');
        PRAGMA user_version=10;""")
    conn.row_factory = dbmod._dict_factory
    dbmod._migrate(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    assert "local" in cols and conn.execute("SELECT local FROM users").fetchone()["local"] == 0
    assert dbmod.SCHEMA_VERSION >= 11
    conn.close()


def test_frontend_english_layer_and_nav():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert "/static/x_i18n.js" in html and html.index("x_i18n.js") > html.index("core.js")
    i18n = (ROOT / "app/static/x_i18n.js").read_text(encoding="utf-8")
    assert 'lang === "en"' in i18n and '"随手记与待办": "Notes & Tasks"' in i18n
    nav = (ROOT / "app/static/nav.js").read_text(encoding="utf-8")
    assert 'LOCAL_PAGES = new Set(["home", "rpt", "circle", "notices"])' in nav
    roles_js = (ROOT / "app/static/roles.js").read_text(encoding="utf-8")
    assert 'key: "local", name: "属地员工"' in roles_js and 'role: "tech", local: true' in roles_js
