"""缩略图生成（Pillow）"""
import io
import os
from typing import Optional

from PIL import Image as PILImage

# 缩略图尺寸
THUMBNAIL_SIZE = (200, 200)
THUMBNAIL_QUALITY = 85


def generate_thumbnail(file_path: str, output_path: Optional[str] = None) -> str:
    """生成缩略图

    Args:
        file_path: 原图路径
        output_path: 缩略图输出路径（为空则在同目录下生成 thumb_ 前缀文件）

    Returns:
        缩略图文件路径
    """
    if output_path is None:
        dir_name = os.path.dirname(file_path)
        base_name = os.path.basename(file_path)
        name, ext = os.path.splitext(base_name)
        output_path = os.path.join(dir_name, f"thumb_{name}.jpg")

    try:
        with PILImage.open(file_path) as img:
            # 转换为 RGB（处理 RGBA/P 等）
            if img.mode in ("RGBA", "P", "LA"):
                img = img.convert("RGB")
            img.thumbnail(THUMBNAIL_SIZE, PILImage.LANCZOS)
            img.save(output_path, "JPEG", quality=THUMBNAIL_QUALITY)
    except Exception as e:
        # 如果生成失败，返回原图路径
        return file_path

    return output_path


def generate_thumbnail_from_bytes(file_bytes: bytes, output_path: str) -> str:
    """从字节流生成缩略图"""
    try:
        img = PILImage.open(io.BytesIO(file_bytes))
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        img.thumbnail(THUMBNAIL_SIZE, PILImage.LANCZOS)
        img.save(output_path, "JPEG", quality=THUMBNAIL_QUALITY)
    except Exception:
        return ""
    return output_path
