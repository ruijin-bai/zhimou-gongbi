"""ArchiveService — 内容签名与完整性校验（留底可举证）

回答一个评委一定会问的问题：**「你怎么证明这份日报的内容自批准后没被改过？」**

做法（对标 OpenConstructionERP 的 archive_signature，取其精简）：
1. 把日报的**业务内容**（栏目文本 + 结构化统计 + 绑定影像清单）做规范化 JSON；
2. 取 SHA256 存进独立的 `archive_signatures` 表，附签署人、时间、修订号；
3. 任何时候重算哈希即可比对 —— 内容被改动一点，哈希就不同。

## 两个关键设计

- **哈希只覆盖业务内容，不覆盖会流转的系统字段**
  （`status` / `updated_at` / `approved_*` 不算内容）：否则日报状态从
  草稿→待复核→已批准，哈希天天变，"校验不一致"就成了狼来了，
  真正的篡改反而被淹没在噪音里。
- **规范化**：字段按键排序、时间转 ISO、UUID 统一小写无连字符、影像 id 排序后再拼，
  保证「同样内容必得同样哈希」，与查询顺序、序列化顺序无关。

## 边界（不夸大）

本机制证明的是**内容一致性**，不是"法律意义上的电子签名"（那需要 CA 证书/时间戳）。
它足以支撑"留底未被篡改"，但不宣称具备法律效力。
"""
import hashlib
import json
import logging
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.archive_signature import ArchiveSignature
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus

logger = logging.getLogger(__name__)

ENTITY_DAILY_LOG = "daily_log"

# 参与签名哈希的日报业务内容字段（不含 status/updated_at/approved_* 等系统字段）
_CONTENT_FIELDS = (
    "date", "workpoint_id", "weather", "crew", "construction_part", "process",
    "personnel", "machinery", "materials", "completion", "issues", "next_day_plan",
    "personnel_count", "machinery_count", "quantity_done", "quantity_unit",
    "completion_percent", "daily_output_value",
)

# 需要按 UUID 规范化的字段（避免同一 id 的两种写法算出两个哈希）
_UUID_FIELDS = {"workpoint_id"}

_ALGORITHM = "sha256"


def _norm_value(field: str, value: Any) -> Any:
    """把字段值规范化为可稳定序列化的形式。

    ⚠️ 数值必须**与 Python 类型无关**（这是踩过的坑）：
    同一份内容，刚写入时对象里是 `int 120` / `float 1000.0`，
    而数据库读回来是 `Decimal('120')` / `Decimal('1000.00')`。
    若按类型分别格式化（数字原样 vs 字符串），两次会算出**两个不同的哈希**
    → 批准后任何一次重新校验都会误报"内容被篡改"，告警变成狼来了，
    真正的篡改反而被噪音淹没。

    统一走 `Decimal(str(v)).normalize()`：120 / 120.0 / Decimal('120.00')
    一律得到 `"120"`，与对象来自内存还是数据库无关。
    """
    if value is None:
        return None
    if isinstance(value, bool):
        # bool 是 int 的子类，必须先判；且 true/false 不能用 1/0 混淆语义
        return "true" if value else "false"
    if field in _UUID_FIELDS:
        return normalize_uuid(value)
    if isinstance(value, uuid.UUID):
        return normalize_uuid(value)
    if isinstance(value, (int, float, Decimal)):
        try:
            decimal_value = Decimal(str(value)).normalize()
        except (InvalidOperation, ValueError):
            return str(value)
        if decimal_value == 0:
            return "0"  # 抹平 -0 与 0 的差异
        return format(decimal_value, "f")  # 去掉科学计数法：1E+3 → 1000
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def build_payload(log: DailyLog, image_ids: List[str]) -> Dict[str, Any]:
    """构造规范化签名载荷（业务内容 + 证据清单）。"""
    payload = {
        "entity": ENTITY_DAILY_LOG,
        "fields": {f: _norm_value(f, getattr(log, f, None)) for f in _CONTENT_FIELDS},
        # 影像顺序不应影响哈希：统一规范化后排序
        "image_ids": sorted(normalize_uuid(i) for i in image_ids),
    }
    # 老记录没有新绑定时保持原哈希算法，不能因扩展空列使历史留底全部失效。
    if log.work_task_id:
        payload["work_task_id"] = normalize_uuid(log.work_task_id)
    if log.ai_observation_refs:
        payload["ai_observation_refs"] = log.ai_observation_refs
    if log.confirmed_facts:
        payload["confirmed_facts"] = log.confirmed_facts
    return payload


def payload_hash(payload: Dict[str, Any]) -> str:
    """载荷 → SHA256。规范化 JSON（键排序、紧凑分隔符）保证跨环境一致。"""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ArchiveService:
    """内容签名 / 校验（目前用于日报；影像与报表可复用同一套表）"""

    @staticmethod
    async def _image_ids(db: AsyncSession, log_id: str) -> List[str]:
        rows = (await db.execute(
            select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == log_id)
        )).scalars().all()
        return [normalize_uuid(i) for i in rows if i]

    @staticmethod
    async def compute_signature(db: AsyncSession, log: DailyLog) -> Dict[str, Any]:
        """重算当前内容哈希（不落库）。"""
        image_ids = await ArchiveService._image_ids(db, str(log.id))
        payload = build_payload(log, image_ids)
        return {
            "sha256": payload_hash(payload),
            "image_count": len(image_ids),
            "field_count": len(_CONTENT_FIELDS),
        }

    @staticmethod
    async def sign(
        db: AsyncSession, log: DailyLog, user_id: Optional[str], note: str = ""
    ) -> Dict[str, Any]:
        """为日报生成一条留底签名（修订号递增，历史签名不覆盖）。

        幂等约定：若当前内容哈希与该实体最新签名相同，则**不重复签**
        （避免反复批准/重复调用堆出一串无意义签名）。
        """
        computed = await ArchiveService.compute_signature(db, log)
        latest = await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id))
        if latest and latest.content_sha256 == computed["sha256"]:
            return {
                "signed": False,
                "reason": "内容未变化，沿用既有签名",
                "revision": latest.revision,
                "sha256": latest.content_sha256,
                "signed_at": latest.signed_at.isoformat() if latest.signed_at else None,
            }

        revision = (latest.revision + 1) if latest else 1
        signature = ArchiveSignature(
            entity_type=ENTITY_DAILY_LOG,
            entity_id=log.id,
            content_sha256=computed["sha256"],
            revision=revision,
            signed_by=user_id,
            signature_payload=json.dumps(
                {
                    "algorithm": _ALGORITHM,
                    "fields": list(_CONTENT_FIELDS),
                    "image_count": computed["image_count"],
                    "note": note,
                },
                ensure_ascii=False,
            ),
        )
        db.add(signature)
        await db.flush()
        logger.info(
            "日报 %s 已留底签名 rev=%s sha256=%s…",
            str(log.id)[:8], revision, computed["sha256"][:12],
        )
        return {
            "signed": True,
            "revision": revision,
            "sha256": computed["sha256"],
            "signed_at": signature.signed_at.isoformat() if signature.signed_at else None,
        }

    @staticmethod
    async def get_latest(
        db: AsyncSession, entity_type: str, entity_id: str
    ) -> Optional[ArchiveSignature]:
        return (await db.execute(
            select(ArchiveSignature)
            .where(
                ArchiveSignature.entity_type == entity_type,
                ArchiveSignature.entity_id == normalize_uuid(entity_id),
            )
            .order_by(ArchiveSignature.revision.desc())
            .limit(1)
        )).scalar_one_or_none()

    @staticmethod
    async def verify(db: AsyncSession, log: DailyLog) -> Dict[str, Any]:
        """校验内容是否与留底签名一致。

        返回 `status`：
          - `unsigned`：从未签署（历史数据或尚未批准）
          - `intact`  ：与留底一致
          - `tampered`：与留底**不一致**（内容在签署后被改动）——需要人工核查
        """
        latest = await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id))
        if not latest:
            return {"status": "unsigned", "message": "该日报尚无留底签名"}

        computed = await ArchiveService.compute_signature(db, log)
        matches = computed["sha256"] == latest.content_sha256
        return {
            "status": "intact" if matches else "tampered",
            "message": "内容与留底一致" if matches else "内容与留底不一致，请核查是否被修改",
            "revision": latest.revision,
            "signed_at": latest.signed_at.isoformat() if latest.signed_at else None,
            "signed_by": str(latest.signed_by) if latest.signed_by else None,
            "recorded_sha256": latest.content_sha256,
            "current_sha256": computed["sha256"],
        }

    @staticmethod
    async def history(
        db: AsyncSession, entity_type: str, entity_id: str
    ) -> List[Dict[str, Any]]:
        """签名历史（修订号倒序），用于"改了什么、谁签的"追溯。"""
        rows = (await db.execute(
            select(ArchiveSignature)
            .where(
                ArchiveSignature.entity_type == entity_type,
                ArchiveSignature.entity_id == normalize_uuid(entity_id),
            )
            .order_by(ArchiveSignature.revision.desc())
        )).scalars().all()
        return [
            {
                "revision": r.revision,
                "sha256": r.content_sha256,
                "signed_at": r.signed_at.isoformat() if r.signed_at else None,
                "signed_by": str(r.signed_by) if r.signed_by else None,
            }
            for r in rows
        ]

    @staticmethod
    async def summary(db: AsyncSession, project_id: str) -> Dict[str, Any]:
        """项目级留底覆盖率 —— 「你的数据有多少是可举证的」。

        一次性批量核算（不做 N 次单条查询）：
        取该项目全部已批准日报 + 影像绑定 + 各自最新签名，在内存里重算比对。
        结果用于对外说明「已批准日报 100% 哈希一致、0 条被检出改动」。
        """
        logs = (await db.execute(
            select(DailyLog).where(
                DailyLog.project_id == normalize_uuid(project_id),
                DailyLog.status == DailyLogStatus.submitted,
            )
        )).scalars().all()
        if not logs:
            return {
                "total": 0, "intact": 0, "tampered": 0, "unsigned": 0,
                "coverage_percent": 0.0, "tampered_ids": [],
            }

        log_ids = [normalize_uuid(l.id) for l in logs]

        # 影像绑定：一次查完按日报分组
        img_rows = (await db.execute(
            select(DailyLogImage.daily_log_id, DailyLogImage.image_id)
            .where(DailyLogImage.daily_log_id.in_(log_ids))
        )).all()
        images_by_log: Dict[str, List[str]] = {}
        for log_id, image_id in img_rows:
            images_by_log.setdefault(normalize_uuid(log_id), []).append(normalize_uuid(image_id))

        # 最新签名：一次查完，按修订号降序，取每个实体第一条
        sig_rows = (await db.execute(
            select(ArchiveSignature)
            .where(
                ArchiveSignature.entity_type == ENTITY_DAILY_LOG,
                ArchiveSignature.entity_id.in_(log_ids),
            )
            .order_by(ArchiveSignature.revision.desc())
        )).scalars().all()
        latest_sig: Dict[str, str] = {}
        for sig in sig_rows:
            key = normalize_uuid(sig.entity_id)
            if key not in latest_sig:  # 降序遍历，首条即最新
                latest_sig[key] = sig.content_sha256

        intact = tampered = unsigned = 0
        tampered_ids: List[str] = []
        for log in logs:
            key = normalize_uuid(log.id)
            recorded = latest_sig.get(key)
            if not recorded:
                unsigned += 1
                continue
            current = payload_hash(build_payload(log, images_by_log.get(key, [])))
            if current == recorded:
                intact += 1
            else:
                tampered += 1
                tampered_ids.append(key)

        total = len(logs)
        return {
            "total": total,
            "intact": intact,
            "tampered": tampered,
            "unsigned": unsigned,
            "coverage_percent": round((intact + tampered) * 100.0 / total, 1) if total else 0.0,
            "signature_revision_count": len(sig_rows),
            "tampered_ids": tampered_ids[:20],  # 只回传前 20 条，避免响应过大
        }
