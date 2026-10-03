"""JWT 工具 — Token 生成/验证 + 退出失效（jti 吊销）"""
import secrets
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Dict, Optional, Tuple

from jose import JWTError, jwt
import bcrypt

from app.config import settings


# ===== 退出登录：服务端令牌吊销集合（内存，单进程有效） =====
# 说明：基于 uvicorn --workers 1 的部署；多 worker / 多实例需改为共享存储（Redis）。
# 保存被吊销的 jti → exp(过期时间, epoch 秒) 映射，重启后自动清空
# （已签发但未吊销的 token 在过期前仍可用）。
# TODO(security): 多 worker/多实例部署需将吊销集合迁移到共享存储(如 Redis)以支持跨进程吊销与持久化。
_revoked_jti: Dict[str, Optional[float]] = {}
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


def _cleanup_revoked(now: Optional[float] = None) -> None:
    """清理已过期的吊销记录（exp < now 即移除），避免内存只增不减。

    调用方必须已持有 _revoked_lock。
    """
    if now is None:
        now = datetime.now(timezone.utc).timestamp()
    expired = [jti for jti, exp in _revoked_jti.items() if exp is not None and exp < now]
    for jti in expired:
        _revoked_jti.pop(jti, None)


def _is_revoked(payload: Dict[str, Any]) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    with _revoked_lock:
        _cleanup_revoked()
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


def get_jti_and_exp(token: str) -> Tuple[Optional[str], Optional[float]]:
    """仅解码（不校验吊销），取出 (jti, exp)，用于退出时吊销并记录过期时间。

    解码失败返回 (None, None)。
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None, None
    exp = payload.get("exp")
    return payload.get("jti"), float(exp) if exp is not None else None


def revoke_token(jti: str, exp: Optional[float] = None) -> None:
    """吊销某个 jti（退出登录时调用）。

    exp 为 token 过期时间(epoch 秒)，用于过期自动清理；未提供则仅记录、不自动清理。
    """
    if not jti:
        return
    with _revoked_lock:
        _revoked_jti[jti] = exp
        _cleanup_revoked()
