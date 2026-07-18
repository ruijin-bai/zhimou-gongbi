"""JWT 工具 — Token 生成/验证 + 退出失效（jti 吊销）"""
import secrets
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Dict, Optional

from jose import JWTError, jwt
import bcrypt

from app.config import settings


# ===== 退出登录：服务端令牌吊销集合（内存，单进程有效） =====
# 说明：基于 uvicorn --workers 1 的部署；多 worker / 多实例需改为共享存储（Redis）。
# 仅保存被吊销的 jti，重启后自动清空（已签发但未吊销的 token 在过期前仍可用）。
_revoked_jti: set = set()
_revoked_lock = Lock()

# 用于"用户不存在"时的恒定时间假校验，缓解时序用户枚举
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt())


def hash_password(password: str) -> str:
    """密码哈希（bcrypt）"""
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码（恒定时间比较）"""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def _is_revoked(payload: Dict[str, Any]) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    with _revoked_lock:
        return jti in _revoked_jti


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """生成 JWT Token（附带唯一 jti，用于退出时吊销）"""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(hours=settings.JWT_EXPIRE_HOURS)
    )
    to_encode.update({"exp": expire, "jti": secrets.token_urlsafe(16)})
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def verify_access_token(token: str) -> Optional[Dict[str, Any]]:
    """验证 JWT Token，返回 payload 或 None（被吊销的 token 视为无效）"""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
    if _is_revoked(payload):
        return None
    return payload


def get_jti(token: str) -> Optional[str]:
    """仅解码（不校验吊销），取出 jti 用于退出时吊销"""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
    return payload.get("jti")


def revoke_token(jti: str) -> None:
    """吊销某个 jti（退出登录时调用）"""
    if not jti:
        return
    with _revoked_lock:
        _revoked_jti.add(jti)
