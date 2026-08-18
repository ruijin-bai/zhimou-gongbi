"""WorkpointService — 分部分项树 CRUD + 进度产值 + 防环 + 级联删除"""
import logging
from typing import List, Optional

from sqlalchemy import delete, func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.workpoint import Workpoint
from app.schemas.workpoint import WorkpointCreate, WorkpointUpdate

logger = logging.getLogger(__name__)


class WorkpointService:
    """分部分项树节点服务"""

    @staticmethod
    async def list_workpoints(
        db: AsyncSession, status: Optional[object] = None, project_id: Optional[str] = None
    ) -> List[dict]:
        """分部分项平列表（父节点下拉选择用）"""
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
        """创建分部分项节点（计算层级 + 校验父同项目）"""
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
        logger.info("创建分部分项节点: %s (level=%s)", workpoint.name, hierarchy_level)
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def update_node(workpoint_id: str, data: WorkpointUpdate, db: AsyncSession) -> dict:
        """更新分部分项节点（含改父防环校验）"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分部分项不存在")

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
            "progress_percent", "quantity_value", "quantity_unit", "unit_price", "output_value",
        ]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(workpoint, field, value)

        await db.flush()
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def delete_node(workpoint_id: str, db: AsyncSession) -> int:
        """由叶至根显式删除整棵子树，不依赖 SQLite 外键开关。"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分部分项不存在")
        nodes = (await db.execute(
            select(Workpoint.id, Workpoint.parent_id).where(Workpoint.project_id == workpoint.project_id)
        )).all()
        children: dict[str, list[str]] = {}
        for node_id, parent_id in nodes:
            if parent_id:
                children.setdefault(str(parent_id), []).append(str(node_id))
        ordered: list[str] = []
        stack = [str(workpoint.id)]
        while stack:
            node_id = stack.pop()
            ordered.append(node_id)
            stack.extend(children.get(node_id, []))
        # 子节点先删，父节点最后删；即使开发 SQLite 未启用 FK CASCADE 也可靠。
        for node_id in reversed(ordered):
            await db.execute(delete(Workpoint).where(Workpoint.id == node_id))
        await db.flush()
        logger.info("删除分部分项子树: root=%s nodes=%d", workpoint_id, len(ordered))
        return len(ordered)

    @staticmethod
    async def rollup_progress(workpoint_id: str, db: AsyncSession) -> dict:
        """可选增强（Q4 自动折算辅助）：按子节点 quantity_value 加权聚合父 progress_percent。

        非阻断：仅当存在子节点且总工程量 > 0 时回写；否则原样返回。
        """
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分部分项不存在")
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
    async def get_output_value_summary(db: AsyncSession, project_id: str, include_empty: bool = False) -> dict:
        """项目产值汇总：合同产值（分部分项静态）+ 已完成产值（从日报 daily_output_value 汇集）。

        重构要点（白总要求"根据日报数据夯实产值模块"）：
        - 合同/计划产值：读 Workpoint.output_value（静态，BOQ 雏形）
        - 已完成产值：SUM(日报 daily_output_value)，按分部分项分组——日报结构化数据驱动
        - 完成度：已完成/合同（合同为 0 或空时用日报 completion_percent 兜底）
        """
        from app.models.daily_log import DailyLog, DailyLogStatus

        nodes_res = await db.execute(
            select(Workpoint)
            .where(Workpoint.project_id == project_id)
            .order_by(Workpoint.hierarchy_level, Workpoint.name)
        )
        nodes = nodes_res.scalars().all()
        if not nodes:
            return {"total_output_value": 0.0, "completed_value": 0.0, "workpoint_count": 0, "items": []}

        wp_ids = [w.id for w in nodes]

        # 从日报汇集各分部分项已完成产值（仅计已提交日报，按分部分项分组求和）
        daily_agg_res = await db.execute(
            select(
                DailyLog.workpoint_id,
                func.sum(func.coalesce(DailyLog.daily_output_value, 0.0)).label("completed"),
                func.sum(func.coalesce(DailyLog.quantity_done, 0.0)).label("qty_done"),
            ).where(
                and_(
                    DailyLog.workpoint_id.in_(wp_ids),
                    DailyLog.status == DailyLogStatus.submitted,
                )
            ).group_by(DailyLog.workpoint_id)
        )
        daily_map = {row[0]: {"completed": float(row[1] or 0), "qty": float(row[2] or 0)} for row in daily_agg_res.all()}

        items = []
        total_contract = 0.0
        total_completed = 0.0
        for w in nodes:
            contract_val = float(w.output_value) if w.output_value is not None else None
            agg = daily_map.get(w.id, {"completed": 0.0, "qty": 0.0})
            completed_val = round(agg["completed"], 2)
            # 完成度：优先已完成/合同（产值完成率）；合同为空则用分部分项静态 progress_percent（形象进度），标注口径
            if contract_val and contract_val > 0:
                progress = round(completed_val / contract_val * 100, 1)
                progress_source = "completed/contract"
            elif w.progress_percent is not None:
                progress = w.progress_percent
                progress_source = "manual_progress"
            else:
                progress = None
                progress_source = None
            total_contract += (contract_val or 0.0)
            total_completed += completed_val
            items.append({
                "id": str(w.id),
                "name": w.name,
                "node_type": w.node_type.value if w.node_type else "unit",
                "hierarchy_level": w.hierarchy_level or 0,
                "contract_value": round(contract_val, 2) if contract_val is not None else None,
                "completed_value": completed_val,
                "quantity_done": round(agg["qty"], 3),
                "quantity_unit": w.quantity_unit,
                "progress_percent": progress,
                "progress_source": progress_source,
            })

        visible_items = items if include_empty else [
            item for item in items
            if item["contract_value"] is not None
            or (item["completed_value"] or 0) != 0
            or item["progress_percent"] is not None
            or (item["quantity_done"] or 0) != 0
        ]
        return {
            "total_output_value": round(total_contract, 2),  # 合同总产值
            "total_completed_value": round(total_completed, 2),  # 已完成产值（日报汇集）
            "overall_progress": round(total_completed / total_contract * 100, 1) if total_contract > 0 else None,
            "workpoint_count": len(visible_items),
            "total_workpoint_count": len(items),
            "hidden_empty_count": len(items) - len(visible_items),
            "items": visible_items,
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
        "unit_price": float(w.unit_price) if w.unit_price is not None else None,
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
