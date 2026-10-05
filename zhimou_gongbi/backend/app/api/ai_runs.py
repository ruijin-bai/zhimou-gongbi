from uuid import UUID
from datetime import date
from fastapi import APIRouter,Depends
from app.dependencies import get_db
from app.core.permissions import require_permission,assert_project_access
from app.core.permission_codes import Permissions
from app.core.exceptions import NotFoundException
from app.models.project import Project
from app.schemas.ai_run import CaptureAIRequest,AIBudgetUpdate,ReportAIRequest,ReportAIAttach,ManagementAIRequest
from app.schemas.common import ApiResponse
from app.schemas.image_clue import ImageClueRequest,ImageClueDecisionRequest
from app.services.ai_run_service import AIRunService

router=APIRouter()

@router.post('/image-clues')
async def create_image_clues(data:ImageClueRequest,db=Depends(get_db),user=Depends(require_permission(Permissions.RECOGNITION_EXECUTE))):
    from app.services.image_clue_service import ImageClueService
    run=await ImageClueService.create(db,data,user)
    return ApiResponse.success(data=await ImageClueService.view(db,run.id,user))

@router.get('/image-clues/{run_id}')
async def get_image_clues(run_id:UUID,db=Depends(get_db),user=Depends(require_permission(Permissions.RECOGNITION_VIEW))):
    from app.services.image_clue_service import ImageClueService
    return ApiResponse.success(data=await ImageClueService.view(db,run_id,user))

@router.get('/image-clues')
async def list_image_clues(project_id:UUID,image_id:UUID|None=None,db=Depends(get_db),user=Depends(require_permission(Permissions.RECOGNITION_VIEW))):
    from app.services.image_clue_service import ImageClueService
    return ApiResponse.success(data=await ImageClueService.list(db,project_id,image_id,user))

@router.post('/image-clues/{run_id}/{clue_index}/decision')
async def decide_image_clue(run_id:UUID,clue_index:int,data:ImageClueDecisionRequest,
        db=Depends(get_db),user=Depends(require_permission(Permissions.ISSUES_DISCOVER))):
    from app.services.image_clue_service import ImageClueService
    return ApiResponse.success(data=await ImageClueService.decide(db,run_id,clue_index,data,user))

@router.post('/management')
async def create_management(data:ManagementAIRequest,db=Depends(get_db),user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    from app.services.management_ai_service import ManagementAIService
    run=await ManagementAIService.create(db,data,user)
    return ApiResponse.success(data=await ManagementAIService.view(db,run.id,user))

@router.get('/management/{run_id}')
async def get_management(run_id:UUID,db=Depends(get_db),user=Depends(require_permission(Permissions.COCKPIT_VIEW))):
    from app.services.management_ai_service import ManagementAIService
    return ApiResponse.success(data=await ManagementAIService.view(db,run_id,user))

@router.get('/management')
async def list_management(project_id:UUID,as_of:date|None=None,db=Depends(get_db),user=Depends(require_permission(Permissions.COCKPIT_VIEW))):
    from app.services.management_ai_service import ManagementAIService
    return ApiResponse.success(data=await ManagementAIService.list(db,project_id,as_of,user))

@router.post('/report-narrative')
async def create_report(data:ReportAIRequest,db=Depends(get_db),user=Depends(require_permission(Permissions.REPORTS_EDIT))):
    from app.services.report_ai_run_service import ReportAIRunService
    run=await ReportAIRunService.create(db,data,user)
    return ApiResponse.success(data=await AIRunService.refreshed(db,run))

@router.post('/report-narrative/{run_id}/attach')
async def attach_report(run_id:UUID,data:ReportAIAttach,db=Depends(get_db),user=Depends(require_permission(Permissions.REPORTS_EDIT))):
    from app.services.report_ai_run_service import ReportAIRunService
    return ApiResponse.success(data=await ReportAIRunService.attach(db,run_id,data.expected_version,user))

@router.post('/capture')
async def create_capture(data:CaptureAIRequest,db=Depends(get_db),user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    run=await AIRunService.create_capture(db,data,user)
    return ApiResponse.success(data=await AIRunService.refreshed(db,run))

@router.get('/budget/{project_id}')
async def get_budget(project_id:UUID,db=Depends(get_db),user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    await assert_project_access(user,str(project_id),db)
    project=await db.get(Project,str(project_id))
    if not project: raise NotFoundException('项目不存在')
    return ApiResponse.success(data=await AIRunService.budget(db,project))

@router.put('/budget/{project_id}')
async def put_budget(project_id:UUID,data:AIBudgetUpdate,db=Depends(get_db),user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    return ApiResponse.success(data=await AIRunService.update_budget(db,project_id,data,user))

@router.get('/{run_id}')
async def get_run(run_id:UUID,db=Depends(get_db),user=Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    return ApiResponse.success(data=await AIRunService.refreshed(db,await AIRunService.load(db,run_id,user)))
