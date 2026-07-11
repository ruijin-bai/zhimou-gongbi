"""EXIF 元数据提取（exifread + Pillow）"""
import io
import logging
from datetime import datetime
from typing import Any, Dict, Optional

import exifread
from PIL import Image as PILImage

logger = logging.getLogger(__name__)


def extract_exif(file_bytes: bytes) -> Dict[str, Any]:
    """从图片字节流提取 EXIF 元数据"""
    exif_data: Dict[str, Any] = {}

    try:
        # 使用 exifread 提取
        tags = exifread.process_file(io.BytesIO(file_bytes), details=False)
        for tag_name, tag_value in tags.items():
            exif_data[tag_name] = str(tag_value)

        # 提取常用字段
        if "EXIF DateTimeOriginal" in tags:
            dt_str = str(tags["EXIF DateTimeOriginal"])
            try:
                exif_data["capture_time"] = datetime.strptime(
                    dt_str, "%Y:%m:%d %H:%M:%S"
                ).isoformat()
            except ValueError:
                pass

        # GPS 信息
        if "GPS GPSLatitude" in tags:
            lat = _convert_gps(tags.get("GPS GPSLatitude"), tags.get("GPS GPSLatitudeRef"))
            lon = _convert_gps(tags.get("GPS GPSLongitude"), tags.get("GPS GPSLongitudeRef"))
            if lat is not None and lon is not None:
                exif_data["gps"] = {"latitude": lat, "longitude": lon}

    except Exception as e:
        logger.warning("EXIF 提取失败: %s", e)

    # 使用 Pillow 获取图片尺寸
    try:
        img = PILImage.open(io.BytesIO(file_bytes))
        exif_data["width"] = img.width
        exif_data["height"] = img.height
        exif_data["format"] = img.format
    except Exception as e:
        logger.warning("图片信息读取失败: %s", e)

    return exif_data


def get_capture_time(exif_data: Dict[str, Any]) -> Optional[datetime]:
    """从 EXIF 数据获取拍摄时间"""
    time_str = exif_data.get("capture_time")
    if time_str:
        try:
            return datetime.fromisoformat(time_str)
        except (ValueError, TypeError):
            pass
    return None


def _convert_gps(gps_value, ref) -> Optional[float]:
    """转换 GPS 坐标为十进制度"""
    if not gps_value:
        return None
    try:
        values = [float(v.num) / float(v.den) for v in gps_value.values]
        result = values[0] + values[1] / 60 + values[2] / 3600
        if ref and str(ref) == "S" or (ref and str(ref) == "W"):
            result = -result
        return round(result, 6)
    except Exception:
        return None
