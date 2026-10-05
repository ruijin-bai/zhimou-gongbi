"""周报月报路由 — /reports weekly/monthly（注入项目过滤 + 越权校验）"""
import logging
from uuid import UUID
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db, get_current_user
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission, resolve_project_query_scope
from app.models.user import User, UserRole
from app.models.report import WeeklyReport, MonthlyReport
from app.models.workpoint import Workpoint
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.schemas.common import ApiResponse
from app.schemas.report import WeeklyReportGenerate, WeeklyReportUpdate, MonthlyReportGenerate, MonthlyReportUpdate, ReportRevisionRequest
from app.services.report_service import ReportService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.REPORTS_VIEW))])


def _readonly_report_payload(report, user):
    if user.role == UserRole.viewer and report.get("ledger_snapshot"):
        snapshot = report["ledger_snapshot"]
        report["ledger_snapshot"] = {**snapshot, "records": [
            {key: item.get(key) for key in ("source_kind", "source_id", "content_sha256")}
            for item in snapshot.get("records", [])]}
        if snapshot.get('field_notes'):
            notes = snapshot['field_notes']
            report['ledger_snapshot']['field_notes'] = {'version': notes['version'], 'basis': notes['basis'],
                'data_gaps': notes['data_gaps'], 'counts': {key: len(value) for key, value in notes.items() if isinstance(value, list) and key != 'data_gaps'}}
    return report


async def _assert_report_read(user, report, db):
    await assert_project_access(user, report.get("project_id"), db)
    if user.role == UserRole.viewer and report.get("status") != "submitted":
        raise ForbiddenException("领导只读账号仅能查看已提交报告")
    _readonly_report_payload(report, user)


# ===== 周报 =====

@router.get("/weekly")
async def list_weekly_reports(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """周报列表（注入后端强制 project 过滤）"""
    scope = await resolve_project_query_scope(user, project_id, db)
    result = await ReportService.list_weekly_reports(
        db, workpoint_id, project_id=scope.project_id, allow_all=scope.all_projects,
    )
    if user.role == UserRole.viewer:
        result = [r for r in result if r.get("status") == "submitted"]
        result = [_readonly_report_payload(r, user) for r in result]
    return ApiResponse.success(data=result)


@router.post("/weekly/generate")
async def generate_weekly_report(
    data: WeeklyReportGenerate,
    as_of: Optional[date] = None,
    fact_cutoff: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_GENERATE)),
):
    """生成周报草稿（按分项；workpoint_id 留空 = 项目级汇总周报：全项目合计 + 分项排行与红黄绿灯）"""
    if not data.workpoint_id:
        # 项目级周报：一份汇总替代 generate-all 的 N 份分项周报
        scope = await resolve_project_query_scope(user, UUID(data.project_id) if data.project_id else None, db)
        if scope.project_id is None:
            raise NotFoundException("请选择分项，或指定项目以生成项目级汇总周报")
        result = await ReportService.generate_weekly_report(
            data.week_start.isoformat(), None, db,
            regenerate=data.regenerate, project_id=scope.project_id, as_of=as_of, fact_cutoff=fact_cutoff,
        )
        return ApiResponse.success(data=result, message="项目级周报草稿生成成功")

    # F-06：校验目标分项归属项目，越权返回 403
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await ReportService.generate_weekly_report(data.week_start.isoformat(), data.workpoint_id, db, regenerate=data.regenerate, as_of=as_of, fact_cutoff=fact_cutoff)
    return ApiResponse.success(data=result, message="周报草稿生成成功")


@router.post("/weekly/generate-all")
async def generate_all_weekly_reports(
    week_start: str,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_GENERATE)),
):
    """一键为项目下全部分项生成周报草稿（资料员批量操作）"""
    scope = await resolve_project_query_scope(user, project_id, db)
    if scope.project_id is None:
        return ApiResponse.success(data=[])
    result = await ReportService.generate_all_weekly(week_start, scope.project_id, db)
    return ApiResponse.success(data=result, message=f"已生成/刷新 {len(result)} 份周报")


@router.get("/weekly/{report_id}")
async def get_weekly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """周报详情（越权 403）"""
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    return ApiResponse.success(data=report)


@router.patch("/weekly/{report_id}")
async def update_weekly_report(
    report_id: str,
    data: WeeklyReportUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    """更新周报"""
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.update_weekly_report(report_id, data, db)
    return ApiResponse.success(data=result, message="周报已保存")


@router.post("/weekly/{report_id}/submit")
async def submit_weekly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_SUBMIT)),
):
    """提交周报"""
    # F-06：校验报表归属项目，越权返回 403
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.submit_weekly_report(report_id, db)
    return ApiResponse.success(data=result, message="周报已提交")


@router.post("/weekly/{report_id}/revisions")
async def create_weekly_revision(
    report_id: str,
    data: ReportRevisionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.create_weekly_revision(report_id, data.reason, db)
    return ApiResponse.success(data=result, message="周报修订草稿已创建")


# ===== 月报 =====

@router.get("/monthly")
async def list_monthly_reports(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """月报列表（注入后端强制 project 过滤）"""
    scope = await resolve_project_query_scope(user, project_id, db)
    result = await ReportService.list_monthly_reports(
        db, workpoint_id, project_id=scope.project_id, allow_all=scope.all_projects,
    )
    if user.role == UserRole.viewer:
        result = [r for r in result if r.get("status") == "submitted"]
        result = [_readonly_report_payload(r, user) for r in result]
    return ApiResponse.success(data=result)


@router.post("/monthly/generate")
async def generate_monthly_report(
    data: MonthlyReportGenerate,
    as_of: Optional[date] = None,
    fact_cutoff: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_GENERATE)),
):
    """生成月报草稿（按分项；workpoint_id 留空 = 项目级汇总月报）"""
    if not data.workpoint_id:
        scope = await resolve_project_query_scope(user, UUID(data.project_id) if data.project_id else None, db)
        if scope.project_id is None:
            raise NotFoundException("请选择分项，或指定项目以生成项目级汇总月报")
        result = await ReportService.generate_monthly_report(
            data.month, None, db, regenerate=data.regenerate, project_id=scope.project_id, as_of=as_of, fact_cutoff=fact_cutoff,
        )
        return ApiResponse.success(data=result, message="项目级月报草稿生成成功")

    # F-06：校验目标分项归属项目，越权返回 403
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await ReportService.generate_monthly_report(data.month, data.workpoint_id, db, regenerate=data.regenerate, as_of=as_of, fact_cutoff=fact_cutoff)
    return ApiResponse.success(data=result, message="月报草稿生成成功")


@router.post("/monthly/generate-all")
async def generate_all_monthly_reports(
    month: str,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_GENERATE)),
):
    """一键为项目下全部分项生成月报草稿（资料员批量操作）"""
    scope = await resolve_project_query_scope(user, project_id, db)
    if scope.project_id is None:
        return ApiResponse.success(data=[])
    result = await ReportService.generate_all_monthly(month, scope.project_id, db)
    return ApiResponse.success(data=result, message=f"已生成/刷新 {len(result)} 份月报")


@router.get("/monthly/{report_id}")
async def get_monthly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """月报详情（越权 403）"""
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    return ApiResponse.success(data=report)


@router.patch("/monthly/{report_id}")
async def update_monthly_report(
    report_id: str,
    data: MonthlyReportUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    """更新月报"""
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.update_monthly_report(report_id, data, db)
    return ApiResponse.success(data=result, message="月报已保存")


@router.post("/monthly/{report_id}/submit")
async def submit_monthly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_SUBMIT)),
):
    """提交月报"""
    # F-06：校验报表归属项目，越权返回 403
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.submit_monthly_report(report_id, db)
    return ApiResponse.success(data=result, message="月报已提交")


@router.post("/monthly/{report_id}/revisions")
async def create_monthly_revision(
    report_id: str,
    data: ReportRevisionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    result = await ReportService.create_monthly_revision(report_id, data.reason, db)
    return ApiResponse.success(data=result, message="月报修订草稿已创建")


# ===== 来源与完整性（T13：报告里每个数字都要能追回去） =====

@router.get("/{report_kind}/{report_id}/sources")
async def list_report_sources(
    report_kind: str,
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
):
    """报告的逐条来源（日报 / 影像 / 实绩行），每条带跳回原记录的路径。

    这是让"报告里的数字能被追问"落地的接口：不再只给一个 JSON 快照。
    """
    if report_kind not in ("weekly", "monthly"):
        raise ValidationException("report_kind 只能是 weekly 或 monthly")
    if report_kind == "weekly":
        report = await ReportService.get_weekly_report(report_id, db)
    else:
        report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)

    from app.services.report_source_service import ReportSourceService

    items = await ReportSourceService.list_sources(db, report_kind=report_kind, report_id=report_id)
    if user.role == UserRole.viewer:
        items = [{**item, "note": None, "link": None} for item in items]
    return ApiResponse.success(data={
        "report_id": report_id,
        "report_kind": report_kind,
        "source_state": report.get("source_state"),
        "frozen": bool(items),
        "items": items,
        "note": (
            "来源未冻结的报告只能靠 source_snapshot 的 JSON 快照，无法逐项跳回；"
            "遇到这种情况请重新生成一次报告。"
        ) if not items else None,
    })


@router.get("/{report_kind}/{report_id}/integrity")
async def check_report_integrity(
    report_kind: str,
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
    facts_only: bool = False,
):
    """逐条校验来源是否仍与引用时一致（含影像**文件字节**摘要比对）。

    三种结论严格区分：intact / changed / unverifiable。
    `unverifiable` 表示历史记录没有摘要，**不等于通过**。
    """
    if report_kind not in ("weekly", "monthly"):
        raise ValidationException("report_kind 只能是 weekly 或 monthly")
    if report_kind == "weekly":
        report = await ReportService.get_weekly_report(report_id, db)
    else:
        report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)

    from app.services.report_source_service import ReportSourceService

    result = await ReportSourceService.verify_integrity(
        db, report_kind=report_kind, report_id=report_id,
        include_optional_images=not (facts_only and bool(report.get("value_report"))),
    )
    result["verification_scope"] = "report_facts" if facts_only and report.get("value_report") else "all_sources_including_optional_images"
    if result["verification_scope"] == "report_facts":
        result["expected_fact_sources"] = len({(item["source_kind"], item["source_id"])
            for item in report["ledger_snapshot"].get("records", []) if item["source_kind"] != "image"})
    if result["verification_scope"] == "report_facts":
        result["expected_fact_sources"] = len({(item["source_kind"], item["source_id"])
            for item in report["ledger_snapshot"].get("records", []) if item["source_kind"] != "image"})
    return ApiResponse.success(data=result)


# ===== 影像证据打包（报表与影像溯源最后一公里） =====

def _build_evidence_zip(report: dict, entries, missing: int = 0) -> str:
    """把影像清单写成一个临时 zip，返回文件路径。"""
    import os
    import tempfile
    import zipfile

    period = report.get("week_start") and f"{report['week_start']}_{report['week_end']}" or report.get("month", "report")
    scope = report.get("workpoint_id") and "分项" or "项目级"
    tmp = os.path.join(tempfile.gettempdir(), f"report_evidence_{report['id']}_{period}.zip")
    manifest = [
        "智眸·工笔 — 报表影像证据包",
        f"报表ID：{report['id']}",
        f"周期：{period}",
        f"范围：{scope}",
        f"影像张数：{len(entries)}",
        f"文件缺失未打包：{missing} 条" if missing else "文件缺失未打包：0 条",
        "",
        "目录结构：<分项>/<序号>_<拍摄日期>.<扩展名>",
        "影像按拍摄时间排序（EXIF 优先，缺失时取上传时间）。",
        "",
        "文件清单：",
    ]
    manifest.extend(f"  {arcname}" for arcname, _ in entries)
    if not entries:
        manifest.append("  （本周期无影像记录）")

    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("影像清单.txt", "\n".join(manifest))
        for arcname, path in entries:
            try:
                zf.write(path, arcname)
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).warning("影像打包失败：%s", path)
    return tmp


@router.get("/weekly/{report_id}/evidence-pack")
async def download_weekly_evidence_pack(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
):
    """打包下载该周报的影像证据（含首末对比清单），供上报/计量附件使用。"""
    import io
    from fastapi.responses import StreamingResponse
    from app.services.export_service import ExportService
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    payload = await ExportService.export_report_package(report_id, "weekly", db)
    return StreamingResponse(io.BytesIO(payload), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="report_{report_id}_evidence.zip"'})


@router.get("/monthly/{report_id}/evidence-pack")
async def download_monthly_evidence_pack(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
):
    """打包下载该月报的影像证据。"""
    import io
    from fastapi.responses import StreamingResponse
    from app.services.export_service import ExportService
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    payload = await ExportService.export_report_package(report_id, "monthly", db)
    return StreamingResponse(io.BytesIO(payload), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="report_{report_id}_evidence.zip"'})


# ===== AI 归纳（本期综述 / 风险提示 / 下期计划建议） =====

@router.post("/weekly/{report_id}/ai-narrative")
async def generate_weekly_ai_narrative(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    """用模型读全周日报，生成综述 + 风险提示 + 下周计划建议（人工可改）。

    无 Key / 调用失败时明确报错（503），不返回模板文本冒充 AI。
    """
    report = await ReportService.get_weekly_report(report_id, db)
    await _assert_report_read(user, report, db)
    from app.services.report_ai_run_service import ReportAIRunService
    result = await ReportAIRunService.legacy_generate(db, report_id, "weekly", user)
    return ApiResponse.success(data=result, message="AI 综述已生成，可人工修改后再使用")


@router.post("/monthly/{report_id}/ai-narrative")
async def generate_monthly_ai_narrative(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_EDIT)),
):
    """用模型读全月日报，生成综述 + 风险提示 + 下月计划建议。"""
    report = await ReportService.get_monthly_report(report_id, db)
    await _assert_report_read(user, report, db)
    from app.services.report_ai_run_service import ReportAIRunService
    result = await ReportAIRunService.legacy_generate(db, report_id, "monthly", user)
    return ApiResponse.success(data=result, message="AI 综述已生成，可人工修改后再使用")


@router.get("/{report_kind}/{report_id}/correction-impact")
async def get_report_correction_impact(report_kind: str, report_id: str, db: AsyncSession = Depends(get_db),
                                       user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    if report_kind not in ("weekly", "monthly"):
        raise ValidationException("report_kind 只能是 weekly 或 monthly")
    report = await (ReportService.get_weekly_report(report_id, db) if report_kind == "weekly" else ReportService.get_monthly_report(report_id, db))
    await _assert_report_read(user, report, db)
    from app.services.report_source_service import ReportSourceService
    return ApiResponse.success(data=await ReportSourceService.correction_impact(db, report_kind=report_kind, report_id=report_id))
