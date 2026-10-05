"""Human clue registration reuses the existing Issue lifecycle, never approves quantity."""
from app.core.exceptions import ForbiddenException, ConflictException, NotFoundException
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.models.capture_record import CaptureItem, CaptureRequestReceipt
from app.schemas.issue import IssueCreate
from app.services.capture_service import CaptureService, digest
from app.services.daily_log_service import _transition_savepoint
from app.services.issue_service import IssueService
from app.core.time_utils import utcnow_naive


class CaptureClueService:
    @staticmethod
    async def reject(db, item_id, data, user):
        if not check_permission(user.role, Permissions.ISSUES_DISCOVER):
            raise ForbiddenException("文字线索办理需要本项目现有问题登记权限")
        async with _transition_savepoint(db):
            item = await db.get(CaptureItem, str(item_id))
            if item is None:
                raise NotFoundException("采集线索不存在")
            record = await CaptureService.load(db, item.record_id, user, write=True, lock=True)
            await db.refresh(item)
            sha = digest({"action": "reject_clue", "item_id": str(item.id), **data.model_dump(mode="json")})
            receipt = await CaptureService.receipt(db, record, data.request_id, sha)
            if receipt is not None:
                return receipt
            await CaptureService.claim(db, record, data.expected_record_version)
            if item.state != "pending_clue" or item.kind not in ("safety_clue", "quality_clue") or item.issue_id or item.clue_disposition:
                raise ConflictException("线索已办理或不在待处理状态，请回看原记录")
            item.state = "rejected_clue"
            item.clue_disposition = {"decision": "rejected", "reason": data.reason, "actor_id": str(user.id),
                "at": utcnow_naive().isoformat() + "Z", "request_id": data.request_id}
            # Accepted input and prior immutable revisions remain intact; rejection is a new revision.
            await CaptureService.revise(db, record, user.id, "reject_clue")
            result = await CaptureService.view(db, record)
            db.add(CaptureRequestReceipt(record_id=record.id, request_id=data.request_id, input_sha256=sha, result=result))
            await db.flush()
            return result

    @staticmethod
    async def confirm(db, item_id, data, user):
        if not check_permission(user.role, Permissions.ISSUES_DISCOVER):
            raise ForbiddenException("文字线索登记需要本项目现有问题登记权限")
        async with _transition_savepoint(db):
            item = await db.get(CaptureItem, str(item_id))
            if item is None:
                raise NotFoundException("采集线索不存在")
            record = await CaptureService.load(db, item.record_id, user, write=True, lock=True)
            # Refresh after parent lock: another request may have linked this item while waiting.
            await db.refresh(item)
            sha = digest({"action": "confirm_clue", "item_id": str(item.id), **data.model_dump(mode="json")})
            receipt = await CaptureService.receipt(db, record, data.request_id, sha)
            if receipt is not None:
                return receipt
            await CaptureService.claim(db, record, data.expected_record_version)
            if item.state != "pending_clue" or item.kind not in ("safety_clue", "quality_clue") or item.issue_id:
                raise ConflictException("线索不在待登记状态，请回看已有问题")
            # Category follows human-selected capture kind; severity and title are explicit human input.
            issue = await IssueService.create_issue(IssueCreate(project_id=str(record.project_id), title=data.title,
                category="安全" if item.kind == "safety_clue" else "质量", risk_level=data.risk_level,
                work_task_id=str(data.work_task_id or item.work_task_id) if data.work_task_id or item.work_task_id else None,
                workpoint_id=str(data.workpoint_id or item.workpoint_id) if data.workpoint_id or item.workpoint_id else None,
                discovery_image_id=str(data.discovery_image_id) if data.discovery_image_id else None),
                str(user.id), db, deduplicate=False, notify=False)
            item.issue_id = issue["id"]
            item.state = "linked"
            # Original author/date/text/accepted snapshot remain unchanged; registrar is separately audited.
            await CaptureService.revise(db, record, user.id, "link_issue")
            result = await CaptureService.view(db, record)
            db.add(CaptureRequestReceipt(record_id=record.id, request_id=data.request_id, input_sha256=sha, result=result))
            await db.flush()
            return result
