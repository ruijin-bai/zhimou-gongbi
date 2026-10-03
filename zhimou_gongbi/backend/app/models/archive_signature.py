"""内容签名留底 —— 「数据怎么保证没被改过」的可举证答案

## 为什么需要

影像溯源留底目前只是**文件关联**：没有任何机制证明"这份日报的内容自批准后未被改动"。
评委只要问一句「你怎么证明数据没被改」，系统答不上来。

对标 OpenConstructionERP 的 `oe_daily_diary_archive_signature`：
`content_sha256` + `signed_at` + `signed_by` + `signature_payload` + `revision`。
本表是其精简落地：内容哈希锁定 + 独立签名记录（不与业务表混放）+ 版本修订号。

## 设计取舍

- **独立表而非日报上加列**：签名是"留底证据"，生命周期与业务数据不同；
  同一实体可以有多次签名（改版后重新签署），用 `revision` 区分，历史签名不覆盖。
- **哈希只覆盖业务内容**，不含 `status` / `updated_at` / `approved_*` 这类
  系统会自行变动的字段 —— 否则日报状态流转（草稿→待复核→已批准）会让哈希
  天天"不一致"，校验就成了狼来了。
- 哈希算法：对固定字段清单做**规范化 JSON**（键排序、时间转 ISO、影像 id 排序）
  后取 SHA256，保证"同样内容必得同样哈希"，与序列化顺序无关。
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class ArchiveSignature(Base):
    """留底签名（内容哈希 + 签署人 + 版本号）"""

    __tablename__ = "archive_signatures"
    __table_args__ = (
        # 与迁移链 023 对齐：按 (实体类型, 实体ID, 修订号) 取签名是最高频查询
        Index("ix_archive_signatures_lookup", "entity_type", "entity_id", "revision"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 通用外键：日报先落地，影像/报表可复用同一套留底机制
    entity_type = Column(String(32), nullable=False, index=True, comment="实体类型，如 daily_log")
    entity_id = Column(StrSafeUUID(as_uuid=True), nullable=False, index=True, comment="实体ID")
    content_sha256 = Column(String(64), nullable=False, comment="内容哈希（SHA256 十六进制）")
    revision = Column(Integer, nullable=False, default=1, comment="修订号（同一实体多次签署时递增）")
    signed_at = Column(DateTime, nullable=False, default=lambda: utcnow_naive(), comment="签署时间")
    signed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True, comment="签署人")
    # 哈希覆盖的字段快照与算法说明：换算法或改字段清单后可追溯当时签的是什么
    signature_payload = Column(Text, nullable=True, comment="签名载荷（算法/字段清单/摘要信息）")

    signer = relationship("User", foreign_keys=[signed_by])
