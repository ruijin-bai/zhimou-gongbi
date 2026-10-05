"""Each authorized module may be retried independently; failed data never becomes zero."""
import logging
from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import require_permission, assert_project_access, check_permission
from app.core.permission_codes import Permissions
from app.core.exceptions import NotFoundException, ForbiddenException
from app.core.time_utils import utcnow_naive, project_date
from app.models.project import Project
from app.models.user import User
from app.dependencies import get_db
from app.schemas.common import ApiResponse
from app.services.workbench_service import WorkbenchService
from app.services.p6_risk_service import parse_fact_cutoff

router = APIRouter()
logger = logging.getLogger(__name__)
Section = Literal['summary', 'progress', 'attention', 'todos', 'configuration', 'reports', 'association']


@router.get('')
async def workbench(project_id: UUID, as_of: date | None = None, fact_cutoff: str | None = None, section: Section | None = None,
                    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.DASHBOARD_VIEW))):
    await assert_project_access(user, str(project_id), db)
    project = await db.get(Project, str(project_id))
    if project is None:
        raise NotFoundException('项目不存在')
    if section == 'association' and not check_permission(user.role, Permissions.DAILY_LOGS_APPROVE):
        raise ForbiddenException('当前岗位不能读取后台任务关联队列')
    instant = utcnow_naive()
    day = as_of or (project_date(instant, project.timezone) if project.timezone else instant.date())
    cutoff = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    sections = [section] if section else ['summary', 'progress', 'attention', 'todos', 'configuration', 'reports']
    modules = {}
    for name in sections:
        try:
            async with db.begin_nested():
                result = await getattr(WorkbenchService, name)(db, project, user, day, cutoff)
            modules[name] = {'state': 'ready', 'data': result, 'read_at': instant.isoformat() + 'Z'}
        except ForbiddenException:
            raise
        except Exception:
            logger.warning('Workbench module unavailable: %s', name)
            modules[name] = {'state': 'failed', 'data': None, 'error': '当前模块暂不可用，请单独重试', 'retry_section': name}
    return ApiResponse.success(data={'project_id': str(project.id), 'role': user.role.value, 'as_of': day.isoformat(),
        'fact_cutoff': cutoff.isoformat() + 'Z' if cutoff else None, 'read_at': instant.isoformat() + 'Z',
        'timezone': project.timezone, 'timezone_state': 'configured' if project.timezone else 'unknown; default date uses UTC and is editable',
        'data_environment': project.data_environment, 'modules': modules})
