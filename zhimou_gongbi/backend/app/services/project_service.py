"""ProjectService — 项目 CRUD + 角色过滤 + 删除下挂校验"""
import logging
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException, ConflictException
from app.models.project import Project, ProjectStatus
from app.models.workpoint import Workpoint
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.schemas.project import ProjectCreate, ProjectUpdate

logger = logging.getLogger(__name__)


async def _attach_counts(db: AsyncSession, projects) -> List[dict]:
    """项目列表附加 workpoint_count / daily_log_count 批量统计"""
    from app.models.daily_log import DailyLog

    if not projects:
        return []
    ids = [p.id for p in projects]
    wp_counts = (
        await db.execute(
            select(Workpoint.project_id, func.count())
            .where(Workpoint.project_id.in_(ids))
            .group_by(Workpoint.project_id)
        )
    ).all()
    dl_counts = (
        await db.execute(
            select(DailyLog.project_id, func.count())
            .where(DailyLog.project_id.in_(ids))
            .group_by(DailyLog.project_id)
        )
    ).all()
    wp_map = {str(pid): c for pid, c in wp_counts}
    dl_map = {str(pid): c for pid, c in dl_counts}
    return [_project_to_dict(p, wp_map.get(str(p.id), 0), dl_map.get(str(p.id), 0)) for p in projects]


class ProjectService:
    """项目服务"""

    @staticmethod
    async def list_projects(
        db: AsyncSession,
        status: Optional[ProjectStatus] = None,
        include_inactive: bool = False,
        viewer: Optional[User] = None,
    ) -> List[dict]:
        """项目列表（按角色强制数据隔离）

        - admin：默认返回 is_active=True 的项目；include_inactive=True 含停用项目。
        - 非 admin：仅返回「归属且启用」的单一项目；未分配项目则返回空列表。
        """
        # 非 admin：从 user_project_links 加载授权项目 ID，返回所有授权且启用的项目
        if viewer is not None and viewer.role != UserRole.admin:
            authorized_subq = (
                select(UserProjectLink.project_id)
                .where(UserProjectLink.user_id == viewer.id)
            )
            query = (
                select(Project)
                .where(Project.id.in_(authorized_subq), Project.is_active == True)  # noqa: E712
            )
            result = await db.execute(query)
            projects = result.scalars().all()
            return await _attach_counts(db, projects)

        # admin：应用 is_active 过滤
        query = select(Project)
        if not include_inactive:
            query = query.where(Project.is_active == True)  # noqa: E712
        if status:
            query = query.where(Project.status == status)
        query = query.order_by(Project.created_at.desc())
        result = await db.execute(query)
        projects = result.scalars().all()

        return await _attach_counts(db, projects)

    @staticmethod
    async def _count_daily_logs(db: AsyncSession, project_ids: list) -> dict:
        rows = (
            await db.execute(
                select(DailyLog.project_id, func.count()).where(
                    DailyLog.project_id.in_(project_ids)
                ).group_by(DailyLog.project_id)
            )
        ).all()
        return {str(pid): c for pid, c in rows}

    @staticmethod
    async def create_project(data: ProjectCreate, db: AsyncSession) -> dict:
        """创建项目"""
        # 检查编号唯一性
        existing = await db.execute(select(Project).where(Project.code == data.code))
        if existing.scalar_one_or_none():
            raise ValidationException(f"项目编号 {data.code} 已存在")

        project = Project(
            name=data.name,
            code=data.code,
            country=data.country,
            location=data.location,
            manager=data.manager,
            status=data.status,
            description=data.description,
            start_date=data.start_date,
            timezone=data.timezone,
            weekly_report_end_weekday=data.weekly_report_end_weekday,
            data_environment=data.data_environment,
            is_active=data.is_active,
        )
        db.add(project)
        await db.flush()
        logger.info("创建项目: %s (%s)", project.name, project.code)
        return _project_to_dict(project, 0)

    @staticmethod
    async def get_project(project_id: str, db: AsyncSession) -> dict:
        """项目详情"""
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")
        return _project_to_dict(project, 0)

    @staticmethod
    async def update_project(project_id: str, data: ProjectUpdate, db: AsyncSession) -> dict:
        """更新项目（支持 is_active 停用/恢复）"""
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")

        # 如果修改了编号，检查唯一性
        if data.code and data.code != project.code:
            existing = await db.execute(select(Project).where(Project.code == data.code))
            if existing.scalar_one_or_none():
                raise ValidationException(f"项目编号 {data.code} 已存在")

        if "timezone" in data.model_fields_set and project.timezone and data.timezone != project.timezone:
            from app.models.daily_log import DailyLog
            count = (await db.execute(select(func.count()).select_from(DailyLog).where(DailyLog.project_id == project.id))).scalar()
            if count:
                raise ValidationException("项目已有施工记录；时区变更须建立新政策版本并对账，不能直接改已有发生日口径")

        for field in [
            "name", "code", "country", "location", "manager",
            "status", "description", "start_date", "is_active", "timezone", "data_environment", "weekly_report_end_weekday",
        ]:
            if field not in data.model_fields_set:
                continue
            value = getattr(data, field, None)
            if value is not None or field == "weekly_report_end_weekday":
                setattr(project, field, value)

        await db.flush()
        return _project_to_dict(project, 0)

    @staticmethod
    async def count_descendants(db: AsyncSession, project_id: str) -> dict:
        """统计项目下挂的各业务表记录数（用于删除前校验）。"""
        from app.models.image import SiteImage
        from app.models.daily_log import DailyLog
        from app.models.report import WeeklyReport, MonthlyReport
        from app.models.production_plan import WeeklyPlanTask

        wp = (await db.execute(
            select(func.count()).select_from(Workpoint).where(Workpoint.project_id == project_id)
        )).scalar() or 0
        img = (await db.execute(
            select(func.count()).select_from(SiteImage).where(SiteImage.project_id == project_id)
        )).scalar() or 0
        dl = (await db.execute(
            select(func.count()).select_from(DailyLog).where(DailyLog.project_id == project_id)
        )).scalar() or 0
        wr = (await db.execute(
            select(func.count()).select_from(WeeklyReport).where(WeeklyReport.project_id == project_id)
        )).scalar() or 0
        mr = (await db.execute(
            select(func.count()).select_from(MonthlyReport).where(MonthlyReport.project_id == project_id)
        )).scalar() or 0
        plans = (await db.execute(
            select(func.count()).select_from(WeeklyPlanTask).where(WeeklyPlanTask.project_id == project_id)
        )).scalar() or 0
        return {
            "workpoints": wp,
            "images": img,
            "daily_logs": dl,
            "weekly_reports": wr,
            "monthly_reports": mr,
            "weekly_plan_tasks": plans,
        }

    @staticmethod
    async def delete_project(db: AsyncSession, project_id: str, force: bool = False) -> None:
        """删除项目

        - 默认（force=False）：若下挂任一业务表记录数 > 0，抛出 ConflictException(409)，
          data 携带各表计数，供前端二次确认。
        - force=True：直接删除（依赖 DB 外键 CASCADE 清下挂数据；不清理 uploads/ 物理文件，留 P2）。
        """
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")

        if not force:
            counts = await ProjectService.count_descendants(db, project_id)
            if any(v > 0 for v in counts.values()):
                raise ConflictException(
                    "项目下存在关联数据，无法删除；如需删除请先清空，或使用强制级联删除",
                    data=counts,
                )

        await db.delete(project)
        await db.flush()


def _project_to_dict(p: Project, workpoint_count: int = 0, daily_log_count: int = 0) -> dict:
    """Project 转 dict"""
    return {
        "id": str(p.id),
        "name": p.name,
        "code": p.code,
        "country": p.country,
        "location": p.location,
        "manager": p.manager,
        "status": p.status.value if p.status else "active",
        "description": p.description,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "timezone": p.timezone,
        "weekly_report_end_weekday": p.weekly_report_end_weekday,
        "data_environment": p.data_environment,
        "is_active": bool(p.is_active),
        "workpoint_count": workpoint_count,
        "daily_log_count": daily_log_count,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }
