"""仿真演示照片：程序绘制的示意图，带"仿真演示"水印；只能作演示材料，不是现场证据。

生成时把预置的隐患/机械"标注"写入 exif_data.simulation，安全巡检员对这类照片
以 sim-annotation 引擎读取标注（明确不是模型识别）。
"""
from __future__ import annotations

import hashlib
import io
import os
import random
import uuid
from datetime import datetime
from typing import Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = ["/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "C:/Windows/Fonts/msyh.ttc",
                    "/System/Library/Fonts/PingFang.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]

PALETTE = {
    "clearing": (122, 150, 92), "excavation": (150, 112, 74), "fill": (176, 140, 98), "subbase": (160, 160, 150),
    "base": (130, 130, 128), "asphalt": (60, 62, 66), "drainage": (110, 120, 130), "pile": (120, 110, 100),
    "concrete": (170, 170, 165), "beam": (150, 150, 155), "deck": (90, 92, 96), "default": (140, 140, 140),
}

HAZARD_LIBRARY: List[Dict] = [
    {"category": "个人防护", "description": "作业人员未佩戴安全帽", "severity": "medium", "confidence": 0.82,
     "location_in_image": "画面左侧人员", "suggested_measure": "立即佩戴安全帽，班前教育并纳入日检"},
    {"category": "临边防护", "description": "基坑/承台开挖临边无防护栏杆", "severity": "high", "confidence": 0.77,
     "location_in_image": "画面中部坑边", "suggested_measure": "设置1.2m防护栏杆及警示标志，夜间加警示灯"},
    {"category": "机械作业", "description": "挖掘机作业半径内有人员停留", "severity": "high", "confidence": 0.74,
     "location_in_image": "挖掘机右侧", "suggested_measure": "设置作业警戒区并安排专人指挥"},
    {"category": "交通导改", "description": "施工区与社会车道之间缺少隔离与警示", "severity": "medium", "confidence": 0.69,
     "location_in_image": "画面右侧车道", "suggested_measure": "补设水马/锥桶及反光警示牌"},
    {"category": "临时用电", "description": "电缆拖地且穿越积水区域", "severity": "medium", "confidence": 0.71,
     "location_in_image": "画面下方", "suggested_measure": "电缆架空或穿管保护，配电箱加漏保"},
]


def _font(size: int):
    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def render(*, title: str, subtitle: str, process_group: str = "default", seed: Optional[int] = None,
           hazards: Optional[List[Dict]] = None, equipment: Optional[List[Dict]] = None,
           size=(640, 480)) -> bytes:
    rnd = random.Random(seed)
    w, h = size
    base = PALETTE.get(process_group, PALETTE["default"])
    img = Image.new("RGB", size, (200, 215, 230))
    d = ImageDraw.Draw(img)
    horizon = int(h * 0.42)
    d.rectangle([0, horizon, w, h], fill=base)
    for _ in range(40):  # 地面纹理
        x, y = rnd.randint(0, w), rnd.randint(horizon, h)
        c = tuple(max(0, min(255, v + rnd.randint(-25, 25))) for v in base)
        d.ellipse([x, y, x + rnd.randint(8, 40), y + rnd.randint(3, 12)], fill=c)
    for eq in (equipment or [])[:3]:  # 示意机械
        x = rnd.randint(40, w - 200)
        y = rnd.randint(horizon - 30, h - 150)
        d.rectangle([x, y + 40, x + 140, y + 90], fill=(230, 170, 30))
        d.rectangle([x + 90, y, x + 135, y + 45], fill=(210, 150, 20))
        d.ellipse([x + 5, y + 80, x + 45, y + 115], fill=(40, 40, 40))
        d.ellipse([x + 95, y + 80, x + 135, y + 115], fill=(40, 40, 40))
    if hazards:  # 示意人员（隐患场景）
        for i in range(2):
            x = 80 + i * 60 + rnd.randint(0, 30)
            y = horizon + 40
            d.ellipse([x, y, x + 24, y + 24], fill=(120, 80, 60))
            d.rectangle([x + 4, y + 24, x + 20, y + 70], fill=(240, 120, 20))
        d.rectangle([w // 2 - 120, horizon + 60, w // 2 + 120, horizon + 150], outline=(200, 30, 30), width=4)
    d.rectangle([0, 0, w, 64], fill=(0, 0, 0))
    d.text((12, 6), title[:34], fill=(255, 255, 255), font=_font(22))
    d.text((12, 36), subtitle[:48], fill=(220, 220, 220), font=_font(16))
    d.rectangle([0, h - 40, w, h], fill=(180, 20, 20))
    d.text((12, h - 34), "仿真演示 SIMULATED — 非现场照片，不作证据", fill=(255, 255, 255), font=_font(20))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


async def store_sim_image(db, *, project_id, uploaded_by, upload_dir: str, title: str, subtitle: str,
                          process_group: str, capture_time: datetime, workpoint_id=None, hazards=None,
                          equipment=None, seed=None, remark: Optional[str] = None):
    from app.models.image import CaptureMethod, RecognitionStatus, SiteImage
    data = render(title=title, subtitle=subtitle, process_group=process_group, seed=seed, hazards=hazards, equipment=equipment)
    folder = os.path.join(upload_dir, "simulation", capture_time.strftime("%Y-%m-%d"))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}.jpg")
    with open(path, "wb") as f:
        f.write(data)
    image = SiteImage(project_id=project_id, workpoint_id=workpoint_id, file_path=path, thumbnail_path=None,
                      original_filename=f"SIM-{capture_time:%Y%m%d}-{title[:20]}.jpg", file_size=f"{len(data) // 1024}KB",
                      file_size_bytes=len(data), file_type="image/jpeg", capture_time=capture_time,
                      capture_method=CaptureMethod.phone, recognition_status=RecognitionStatus.pending,
                      uploaded_by=uploaded_by, remark=remark or "仿真演示照片",
                      exif_data={"simulation": {"generator": "siteloop-sim v1", "hazards": hazards or [],
                                                "equipment": equipment or [],
                                                "notice": "程序绘制的示意图，标注为预置演示数据，非模型识别"}},
                      content_sha256=hashlib.sha256(data).hexdigest(), source_kind="synthetic")
    db.add(image)
    await db.flush()
    return image
