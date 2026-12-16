"""仅供已验证共享密码的队友入口调用，不在主服务注册匿名路由。"""
from contextlib import closing
from . import db, roles, security
from .main import _account_scope, _local_login_enabled

_ALLOWED = ("tech", "sub_safety", "eng_sup", "safety_sup", "manager", "leader")


def _scope():
    if not _local_login_enabled():
        raise PermissionError("需要真实项目本机入口")
    return (" FROM users u WHERE u.active=1 AND u.role IN ("
            + ",".join("?" for _ in _ALLOWED) + ")" + _account_scope())


def accounts():
    with closing(db.connect()) as conn:
        rows = db.all_(conn, "SELECT u.id,u.username,u.name,u.company,u.role,u.local" + _scope()
                       + " ORDER BY u.id", _ALLOWED)
    return [dict(row, role_name=roles.role_name(row["role"]), org=roles.ROLES[row["role"]]["org"])
            for row in sorted(rows, key=lambda x: roles.ROLE_ORDER.index(x["role"]))]


def login(user_id, ip):
    if type(user_id) is not int or not 0 < user_id < 2**63:
        return None
    with closing(db.connect()) as conn, db.tx(conn):
        u = db.one(conn, "SELECT u.id,u.password_hash,u.session_version" + _scope() + " AND u.id=?", (*_ALLOWED, user_id))
        if not u:
            return None
        db.audit(conn, u["id"], "login", detail=f"ip={ip[:64]} 队友隧道快捷登录（共享验证）")
        return security.issue_token(u["id"], u["password_hash"], u["session_version"], trial=True)
