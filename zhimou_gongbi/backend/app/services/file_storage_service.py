"""FileStorageService — 文件存储抽象 + LocalFileStorage 实现"""
import logging
import os
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


class FileStorageService(ABC):
    """文件存储抽象基类"""

    @abstractmethod
    async def save_file(self, file_bytes: bytes, filename: str, workpoint_name: str, capture_date: str) -> str:
        """保存文件，返回文件路径"""
        ...

    @abstractmethod
    async def get_file_path(self, file_path: str) -> str:
        """获取文件完整路径"""
        ...

    @abstractmethod
    async def delete_file(self, file_path: str) -> None:
        """删除文件"""
        ...


class LocalFileStorage(FileStorageService):
    """本地文件存储实现

    文件存储路径：{UPLOAD_DIR}/{workpoint}/{date}/{uuid}.{ext}
    """

    def __init__(self):
        self.upload_dir = settings.UPLOAD_DIR
        os.makedirs(self.upload_dir, exist_ok=True)

    async def save_file(self, file_bytes: bytes, filename: str, workpoint_name: str, capture_date: str) -> str:
        """保存文件到本地"""
        # 生成存储路径
        safe_wp = "".join(c if c.isalnum() or c in "-_" else "_" for c in workpoint_name or "unknown")
        date_str = capture_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        dir_path = os.path.join(self.upload_dir, safe_wp, date_str)
        os.makedirs(dir_path, exist_ok=True)

        # 生成唯一文件名
        ext = os.path.splitext(filename)[1] or ".jpg"
        unique_name = f"{uuid.uuid4().hex}{ext}"
        file_path = os.path.join(dir_path, unique_name)

        # 写入文件
        with open(file_path, "wb") as f:
            f.write(file_bytes)

        logger.info("文件保存: %s (%d bytes)", file_path, len(file_bytes))
        return file_path

    async def get_file_path(self, file_path: str) -> str:
        """获取文件完整路径"""
        if os.path.isabs(file_path):
            return file_path
        return os.path.join(self.upload_dir, file_path)

    async def delete_file(self, file_path: str) -> None:
        """删除文件"""
        full_path = await self.get_file_path(file_path)
        if os.path.exists(full_path):
            os.remove(full_path)
            logger.info("文件删除: %s", full_path)

    async def file_exists(self, file_path: str) -> bool:
        """检查文件是否存在"""
        full_path = await self.get_file_path(file_path)
        return os.path.exists(full_path)


def get_storage_service() -> FileStorageService:
    """获取存储服务实例"""
    if settings.STORAGE_TYPE == "local":
        return LocalFileStorage()
    else:
        # 预留 MinIO/OSS 扩展
        return LocalFileStorage()
