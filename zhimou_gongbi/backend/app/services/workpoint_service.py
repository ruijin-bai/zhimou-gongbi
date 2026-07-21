"""WorkpointService — 分部分项树 CRUD + 进度产值 + 防环 + 级联删除"""
import logging
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.workpoint import Workpoint
from app.schemas.workpoint import WorkpointCreate, WorkpointUpdate

logger = logging.getLogger(__name__)


class WorkpointService:
    """工点（分部分项树节点）服务"""

    @staticmethod
    async def list_workpoints(
        db: AsyncSession, status: Optional[object] = None, project_id: Optional[str] = None
    ) -> List[dict]:
        """工点平列表（父节点下拉选择用）"""
        query = select(Workpoint).order_by(Workpoint.hierarchy_level, Workpoint.created_at)
        if status is not None:
            query = query.where(Workpoint.status == status)
        if project_id:
            query = query.where(Workpoint.project_id == project_id)
        result = await db.execute(query)
        return [_workpoint_to_dict(w) for w in result.scalars().all()]

    @staticmethod
    async def list_nodes(db: AsyncSession, project_id: str) -> List[dict]:
        """项目全量节点（平铺）"""
        result = await db.execute(
            select(Workpoint)
            .where(Workpoint.project_id == project_id)
            .order_by(Workpoint.hierarchy_level, Workpoint.created_at)
        )
        return [_workpoint_to_dict(w) for w in result.scalars().all()]

    @staticmethod
    async def get_tree(db: AsyncSession, project_id: str) -> List[dict]:
        """项目分部分项树（应用层组装 children[]）"""
        nodes = await WorkpointService.list_nodes(db, project_id)
        return _build_tree(nodes)

    @staticmethod
    async def create_node(data: WorkpointCreate, db: AsyncSession) -> dict:
        """创建工点节点（计算层级 + 校验父同项目）"""
        parent_id = data.parent_id
        hierarchy_level = 0
        if parent_id:
            pres = await db.execute(select(Workpoint).where(Workpoint.id == parent_id))
            parent = pres.scalar_one_or_none()
            if not parent:
                raise NotFoundException("父节点不存在")
            if data.project_id and str(parent.project_id) != str(data.project_id):
                raise ValidationException("父节点不属于当前项目")
            hierarchy_level = (parent.hierarchy_level or 0) + 1

        workpoint = Workpoint(
            project_id=data.project_id,
            name=data.name,
            location=data.location,
            manager=data.manager,
            status=data.status,
            description=data.description,
            parent_id=parent_id,
            hierarchy_level=hierarchy_level,
            node_type=data.node_type,
            code=data.code,
            start_date=data.start_date,
            planned_end_date=data.planned_end_date,
            progress_percent=data.progress_percent,
            quantity_value=data.quantity_value,
            quantity_unit=data.quantity_unit,
            output_value=data.output_value,
        )
        db.add(workpoint)
        await db.flush()
        logger.info("创建工点节点: %s (level=%s)", workpoint.name, hierarchy_level)
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def update_node(workpoint_id: str, data: WorkpointUpdate, db: AsyncSession) -> dict:
        """更新工点节点（含改父防环校验）"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")

        # 改父：防环 + 同项目校验
        if data.parent_id is not None:
            new_parent_id = data.parent_id
            if new_parent_id:
                if str(new_parent_id) == str(workpoint_id):
                    raise ValidationException("不能将节点挂到自身")
                pres = await db.execute(select(Workpoint).where(Workpoint.id == new_parent_id))
                parent = pres.scalar_one_or_none()
                if not parent:
                    raise NotFoundException("父节点不存在")
                if str(parent.project_id) != str(workpoint.project_id):
                    raise ValidationException("父节点不属于当前项目")
                # 新父不能是自身后代（否则成环）
                await _ensure_not_descendant(db, workpoint_id, new_parent_id)
                workpoint.hierarchy_level = (parent.hierarchy_level or 0) + 1
            else:
                workpoint.hierarchy_level = 0
            workpoint.parent_id = new_parent_id

        for field in [
            "project_id", "name", "location", "manager", "status", "description",
            "node_type", "code", "start_date", "planned_end_date",
            "progress_percent", "quantity_value", "quantity_unit", "output_value",
        ]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(workpoint, field, value)

        await db.flush()
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def delete_node(workpoint_id: str, db: AsyncSession) -> None:
        """删除工点节点（依赖 DB 自引用 CASCADE 删除整棵子树）"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")
        await db.delete(workpoint)
        await db.flush()

    @staticmethod
    async def rollup_progress(workpoint_id: str, db: AsyncSession) -> dict:
        """可选增强（Q4 自动折算辅助）：按子节点 quantity_value 加权聚合父 progress_percent。

        非阻断：仅当存在子节点且总工程量 > 0 时回写；否则原样返回。
        """
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")
        children_res = await db.execute(select(Workpoint).where(Workpoint.parent_id == workpoint_id))
        children = children_res.scalars().all()
        total_weight = sum(float(c.quantity_value) if c.quantity_value is not None else 0 for c in children)
        if not children or total_weight <= 0:
            return _workpoint_to_dict(workpoint)
        weighted = sum(
            (float(c.progress_percent) if c.progress_percent is not None else 0)
            * (float(c.quantity_value) if c.quantity_value is not None else 0)
            for c in children
        )
        rolled = round(weighted / total_weight)
        workpoint.progress_percent = max(0, min(100, rolled))
        await db.flush()
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def get_output_value_summary(db: AsyncSession, project_id: str) -> dict:
        """项目产值汇总：合计 output_value（coalesce 0 兜底）+ 逐项明细。

        仅读取 Workpoint.output_value，不改动任何模型字段（最小可用版，
        对应文档规划的 BOQ 模块雏形，尚未做 BOQ 四表 / 填报）。
        """
        total_res = await db.execute(
            select(func.sum(func.coalesce(Workpoint.output_value, 0.0))).where(
                Workpoint.project_id == project_id
            )
        )
        total_raw = total_res.scalar_one_or_none()
        total = round(float(total_raw or 0.0), 2)

        nodes_res = await db.execute(
            select(Workpoint)
            .where(Workpoint.project_id == project_id)
            .order_by(Workpoint.hierarchy_level, Workpoint.name)
        )
        nodes = nodes_res.scalars().all()
        items = [
            {
                "id": str(w.id),
                "name": w.name,
                "node_type": w.node_type.value if w.node_type else "unit",
                "hierarchy_level": w.hierarchy_level or 0,
                "progress_percent": w.progress_percent,
                "output_value": float(w.output_value) if w.output_value is not None else None,
            }
            for w in nodes
        ]
        return {
            "total_output_value": total,
            "workpoint_count": len(items),
            "items": items,
        }


async def _ensure_not_descendant(db: AsyncSession, root_id: str, candidate_parent_id: object) -> None:
    """确保 candidate_parent_id 不是 root_id 的后代（向上回溯父链）"""
    current: object = candidate_parent_id
    visited = set()
    while current:
        if str(current) == str(root_id):
            raise ValidationException("不能将父节点挂到自身的后代（会产生环）")
        if current in visited:
            break
        visited.add(current)
        res = await db.execute(select(Workpoint.parent_id).where(Workpoint.id == current))
        current = res.scalar_one_or_none()


def _workpoint_to_dict(w: Workpoint) -> dict:
    return {
        "id": str(w.id),
        "project_id": str(w.project_id) if w.project_id else None,
        "name": w.name,
        "location": w.location,
        "manager": w.manager,
        "status": w.status.value if w.status else "active",
        "description": w.description,
        "parent_id": str(w.parent_id) if w.parent_id else None,
        "hierarchy_level": w.hierarchy_level or 0,
        "node_type": w.node_type.value if w.node_type else "unit",
        "code": w.code,
        "start_date": w.start_date.isoformat() if w.start_date else None,
        "planned_end_date": w.planned_end_date.isoformat() if w.planned_end_date else None,
        "progress_percent": w.progress_percent,
        "quantity_value": float(w.quantity_value) if w.quantity_value is not None else None,
        "quantity_unit": w.quantity_unit,
        "output_value": float(w.output_value) if w.output_value is not None else None,
        "created_at": w.created_at.isoformat() if w.created_at else None,
        "updated_at": w.updated_at.isoformat() if w.updated_at else None,
    }


def _build_tree(nodes: List[dict]) -> List[dict]:
    """应用层组装分部分项树（children 嵌套）"""
    node_map = {n["id"]: {**n, "children": []} for n in nodes}
    tree: List[dict] = []
    for n in nodes:
        pid = n.get("parent_id")
        if pid and pid in node_map:
            node_map[pid]["children"].append(node_map[n["id"]])
        else:
            tree.append(node_map[n["id"]])
    return tree
