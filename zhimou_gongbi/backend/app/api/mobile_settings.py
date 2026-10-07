from uuid import UUID
import re
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from contextlib import asynccontextmanager
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.dependencies import get_db, get_current_user
from app.core.permissions import assert_project_access, require_admin
from app.core.exceptions import ValidationException, ConflictException, NotFoundException
from app.models.operation_log import OperationLog
from app.models.project import Project
from app.models.user import User
from app.models.workpoint import Workpoint
from app.models.mobile_membership import MobileMembership, MobilePreference
from app.services.notification_service import project_user, mutation_savepoint
from app.schemas.common import ApiResponse
router = APIRouter()

class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    duty: str = Field(min_length=1, max_length=200)

class MembershipInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0)
    unit: str | None = Field(None, max_length=100)
    team: str | None = Field(None, max_length=100)
    leader_id: UUID | None = None
    contact_phone: str | None = Field(None, max_length=30)
    contact_authorized: StrictBool = False
    assignments: list[Assignment] = Field(default_factory=list, max_length=100)

class PreferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0)
    result: StrictBool
    comments: StrictBool
    likes: StrictBool

@asynccontextmanager
async def settings_savepoint(db):
    try:
        async with mutation_savepoint(db): yield
    except IntegrityError as exc:
        raise ConflictException("设置已被其他操作保存，请重新读取") from exc

async def settings_project(user, project, db):
    await assert_project_access(user, project, db)
    record = await db.get(Project, project)
    if record is None or not record.is_active: raise NotFoundException("项目不存在或已停用")

async def membership_data(db, project, target, include_contact=False):
    row = await db.get(MobileMembership, (str(target), str(project)))
    if not row:
        return {"unit": None, "team": None, "leader": None, "assignments": [], "version": 0}
    leader = None
    if row.leader_id:
        try:
            person = await project_user(db, project, row.leader_id)
            leader = {"id": str(person.id), "name": person.full_name, "phone": row.contact_phone if include_contact or row.contact_authorized else None}
        except Exception as exc:
            from app.core.exceptions import AppException
            if not isinstance(exc, AppException): raise
    assignments = []
    for item in row.assignments:
        wp = await db.get(Workpoint, item["id"])
        if wp and str(wp.project_id) == str(project):
            assignments.append({"id": str(wp.id), "name": wp.name, "duty": item["duty"]})
    return {"unit": row.unit, "team": row.team, "leader": leader, "assignments": assignments, "version": row.version, "contact_authorized": row.contact_authorized}

@router.get("/membership")
async def my_membership(project_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await settings_project(user, str(project_id), db)
    return ApiResponse.success(data=await membership_data(db, str(project_id), str(user.id)))

@router.get("/membership/{user_id}")
async def read_member(user_id: UUID, project_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_admin)):
    await settings_project(user, str(project_id), db)
    await project_user(db, str(project_id), str(user_id))
    return ApiResponse.success(data=await membership_data(db, str(project_id), str(user_id), include_contact=True))

@router.put("/membership/{user_id}")
async def maintain_membership(user_id: UUID, project_id: UUID, data: MembershipInput, db: AsyncSession = Depends(get_db), user: User = Depends(require_admin)):
    project, target = str(project_id), str(user_id)
    await settings_project(user, project, db)
    await project_user(db, project, target)
    if data.leader_id: await project_user(db, project, str(data.leader_id))
    if data.contact_phone and (not data.leader_id or not re.fullmatch(r"[+0-9 ()-]{5,30}", data.contact_phone)):
        raise ValidationException("联系方式需有效负责人及合法电话号码")
    if data.contact_authorized and not data.contact_phone:
        raise ValidationException("授权联系需提供电话号码")
    if len({str(i.id) for i in data.assignments}) != len(data.assignments): raise ValidationException("责任部位不能重复")
    for item in data.assignments:
        wp = await db.get(Workpoint, str(item.id))
        if not wp or str(wp.project_id) != project: raise ValidationException("责任部位必须属于当前项目")
        if not item.duty.strip(): raise ValidationException("职责不能为空")
    async with settings_savepoint(db):
        row = await db.scalar(select(MobileMembership).where(MobileMembership.user_id == target, MobileMembership.project_id == project).with_for_update().execution_options(populate_existing=True))
        if (row.version if row else 0) != data.version: raise ConflictException("归属已变更，请刷新")
        fields = dict(unit=data.unit, team=data.team, leader_id=str(data.leader_id) if data.leader_id else None,
            contact_phone=data.contact_phone, contact_authorized=data.contact_authorized,
            assignments=[{"id": str(i.id), "duty": i.duty.strip()} for i in data.assignments], version=data.version+1)
        if row:
            changed = await db.execute(update(MobileMembership).where(MobileMembership.user_id==target,
                MobileMembership.project_id==project, MobileMembership.version==data.version).values(**fields))
            if changed.rowcount != 1: raise ConflictException("归属已变更，请刷新")
        else: row=MobileMembership(user_id=target, project_id=project, **fields);db.add(row)
        await db.flush()
        await db.refresh(row)
    db.add(OperationLog(entity_type="mobile_membership", entity_id=target, action="maintain", operator_id=user.id, remark=f"project={project};version={row.version};assignments={len(row.assignments)}"))
    await db.commit()
    return ApiResponse.success(data=await membership_data(db, project, target))

def preference_data(row):
    return {"result": row.result if row else True, "comments": row.comments if row else True,
            "likes": row.likes if row else False, "version": row.version if row else 0}

@router.get("/preferences")
async def my_preferences(project_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await settings_project(user, str(project_id), db)
    return ApiResponse.success(data=preference_data(await db.get(MobilePreference, (str(user.id), str(project_id)))))

@router.put("/preferences")
async def save_preferences(project_id: UUID, data: PreferenceInput, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    project, target = str(project_id), str(user.id)
    await settings_project(user, project, db)
    async with settings_savepoint(db):
        row = await db.scalar(select(MobilePreference).where(MobilePreference.user_id == target, MobilePreference.project_id == project).with_for_update().execution_options(populate_existing=True))
        if (row.version if row else 0) != data.version: raise ConflictException("偏好已变更，请刷新后重试")
        fields = dict(result=data.result, comments=data.comments, likes=data.likes, version=data.version+1)
        if row:
            changed = await db.execute(update(MobilePreference).where(MobilePreference.user_id==target,
                MobilePreference.project_id==project, MobilePreference.version==data.version).values(**fields))
            if changed.rowcount != 1: raise ConflictException("偏好已变更，请刷新后重试")
        else: row=MobilePreference(user_id=target,project_id=project,**fields);db.add(row)
        await db.flush()
        await db.refresh(row)
    await db.commit()
    return ApiResponse.success(data=preference_data(row))
