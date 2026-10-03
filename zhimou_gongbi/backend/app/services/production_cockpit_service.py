"""计划兑现—工程量产值—影像证据的轻量聚合服务。"""
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException, ValidationException
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.production_plan import WeeklyPlanTask
from app.models.workpoint import Workpoint
from app.schemas.production_cockpit import WeeklyPlanTaskCreate, WeeklyPlanTaskUpdate


def _float(value, digits: int = 3):
    return round(float(value or 0), digits)


def _week_end(week_start: date) -> date:
    return week_start + timedelta(days=6)


def _same_unit(left: Optional[str], right: Optional[str]) -> bool:
    return bool(left and right and left.strip().casefold() == right.strip().casefold())


def _planned_value(task: WeeklyPlanTask) -> Optional[float]:
    if task.target_output_value is not None:
        return _float(task.target_output_value, 2)
    if task.unit_price is not None:
        return round(_float(task.target_quantity) * _float(task.unit_price, 2), 2)
    return None


class ProductionCockpitService:
    """只消费既有 BOQ/WBS、日报、影像，不创建第二套实际填报。"""

    @staticmethod
    async def create_plan(data: WeeklyPlanTaskCreate, user_id: str, db: AsyncSession) -> dict:
        workpoint = await ProductionCockpitService._validate_workpoint(data.project_id, data.workpoint_id, db)
        duplicate = await db.execute(select(WeeklyPlanTask.id).where(
            WeeklyPlanTask.project_id == data.project_id,
            WeeklyPlanTask.workpoint_id == data.workpoint_id,
            WeeklyPlanTask.week_start == data.week_start,
        ))
        if duplicate.scalar_one_or_none():
            raise ValidationException("该 WBS/清单项本周已存在计划任务，请编辑原任务以避免实际量重复汇集")
        # 默认冻结当前 BOQ 单价；调用者可显式覆盖，支持项目按周确认目标产值。
        # model_dump() 已含 unit_price，必须覆盖而不能重复传参（否则 TypeError: multiple values）
        unit_price = data.unit_price if data.unit_price is not None else workpoint.unit_price
        payload = data.model_dump()
        payload["unit_price"] = unit_price
        task = WeeklyPlanTask(**payload, created_by=user_id)
        db.add(task)
        await db.flush()
        return await ProductionCockpitService._task_to_dict(task, db)

    @staticmethod
    async def copy_week_plans(data, user_id: str, db: AsyncSession) -> dict:
        """把某一周的计划复制到另一周（可整体调量）。

        实际工程中下周计划通常只是上周计划调 20%，让项目经理每周重敲
        8 个分项的数量/单价/责任人，两周后这个功能就没人用了——计划不复用，
        计划兑现对照体系就会自然断供。
        """
        if data.from_week_start == data.to_week_start:
            raise ValidationException("源周与目标周不能相同")

        query = select(WeeklyPlanTask).where(
            WeeklyPlanTask.project_id == data.project_id,
            WeeklyPlanTask.week_start == data.from_week_start,
        )
        if data.workpoint_id:
            query = query.where(WeeklyPlanTask.workpoint_id == data.workpoint_id)
        sources = (await db.execute(query)).scalars().all()
        if not sources:
            raise ValidationException("源周没有可复制的计划任务")

        existing_rows = (
            await db.execute(
                select(WeeklyPlanTask).where(
                    WeeklyPlanTask.project_id == data.project_id,
                    WeeklyPlanTask.week_start == data.to_week_start,
                )
            )
        ).scalars().all()
        existing = {str(t.workpoint_id): t for t in existing_rows}

        created, updated, skipped = [], [], []
        for src in sources:
            key = str(src.workpoint_id)
            qty = round(float(src.target_quantity) * float(data.quantity_factor), 3)
            target_value = (
                round(qty * float(src.unit_price), 2) if src.unit_price is not None else None
            )
            payload = {
                "name": src.name,
                "description": src.description,
                "target_quantity": qty,
                "quantity_unit": src.quantity_unit,
                "unit_price": src.unit_price,
                "target_output_value": target_value,
                "owner_name": src.owner_name,
            }
            current = existing.get(key)
            if current and not data.overwrite:
                skipped.append({"workpoint_id": key, "name": src.name, "reason": "目标周已有计划"})
                continue
            if current:
                for field, value in payload.items():
                    setattr(current, field, value)
                updated.append(key)
            else:
                db.add(WeeklyPlanTask(
                    project_id=data.project_id,
                    workpoint_id=src.workpoint_id,
                    week_start=data.to_week_start,
                    created_by=user_id,
                    **payload,
                ))
                created.append(key)
        await db.flush()
        return {
            "created": len(created),
            "updated": len(updated),
            "skipped": len(skipped),
            "skipped_detail": skipped,
            "from_week_start": data.from_week_start.isoformat(),
            "to_week_start": data.to_week_start.isoformat(),
        }

    @staticmethod
    async def list_plans(
        db: AsyncSession, project_id: Optional[str] = None, week_start: Optional[date] = None,
    ) -> list[dict]:
        query = select(WeeklyPlanTask).order_by(WeeklyPlanTask.week_start.desc(), WeeklyPlanTask.created_at.desc())
        if project_id:
            query = query.where(WeeklyPlanTask.project_id == project_id)
        if week_start:
            query = query.where(WeeklyPlanTask.week_start == week_start)
        tasks = (await db.execute(query)).scalars().all()
        return [await ProductionCockpitService._task_to_dict(task, db) for task in tasks]

    @staticmethod
    async def get_plan(plan_id: str, db: AsyncSession) -> dict:
        task = await ProductionCockpitService._get_task(plan_id, db)
        return await ProductionCockpitService._task_to_dict(task, db)

    @staticmethod
    async def update_plan(plan_id: str, data: WeeklyPlanTaskUpdate, db: AsyncSession) -> dict:
        task = await ProductionCockpitService._get_task(plan_id, db)
        changes = data.model_dump(exclude_unset=True)
        for field, value in changes.items():
            setattr(task, field, value)
        if "week_start" in changes:
            duplicate = await db.execute(select(WeeklyPlanTask.id).where(
                WeeklyPlanTask.project_id == task.project_id,
                WeeklyPlanTask.workpoint_id == task.workpoint_id,
                WeeklyPlanTask.week_start == task.week_start,
                WeeklyPlanTask.id != task.id,
            ))
            if duplicate.scalar_one_or_none():
                raise ValidationException("该 WBS/清单项本周已存在计划任务")
        await db.flush()
        return await ProductionCockpitService._task_to_dict(task, db)

    @staticmethod
    async def delete_plan(plan_id: str, db: AsyncSession) -> None:
        task = await ProductionCockpitService._get_task(plan_id, db)
        await db.delete(task)
        await db.flush()

    @staticmethod
    async def summary(
        db: AsyncSession,
        project_id: Optional[str] = None,
        period_start: Optional[date] = None,
        period_end: Optional[date] = None,
        workpoint_id: Optional[str] = None,
        today: Optional[date] = None,
    ) -> dict:
        """汇总计划、已批准日报实际、BOQ 产值和可回看影像证据。

        数量只在计量单位一致时汇集；不同单位绝不强行相加，返回不匹配数量供用户修正。

        today: 进度状态（on_track/at_risk/behind/not_started）判定的基准日，
               默认取当前日期。复盘历史周或编写确定性测试时必须显式注入，
               否则状态会随运行时间漂移。
        """
        today = today or date.today()
        start = period_start or (today - timedelta(days=today.weekday()))
        end = period_end or (start + timedelta(days=6))
        if end < start:
            raise ValidationException("period_end 不能早于 period_start")
        if workpoint_id:
            await ProductionCockpitService._validate_summary_workpoint(project_id, workpoint_id, db)

        task_query = select(WeeklyPlanTask).options(selectinload(WeeklyPlanTask.workpoint)).where(
            WeeklyPlanTask.week_start <= end,
            WeeklyPlanTask.week_start >= start - timedelta(days=6),
        )
        if project_id:
            task_query = task_query.where(WeeklyPlanTask.project_id == project_id)
        if workpoint_id:
            task_query = task_query.where(WeeklyPlanTask.workpoint_id == workpoint_id)
        tasks = list((await db.execute(task_query)).scalars().all())
        if not tasks:
            return ProductionCockpitService._empty_summary(start, end)

        wp_ids = list({task.workpoint_id for task in tasks})
        log_query = select(DailyLog).options(
            selectinload(DailyLog.images).selectinload(DailyLogImage.image)
        ).where(and_(
            DailyLog.workpoint_id.in_(wp_ids),
            DailyLog.status == DailyLogStatus.submitted,
            DailyLog.date >= start,
            DailyLog.date <= end,
        ))
        if project_id:
            log_query = log_query.where(DailyLog.project_id == project_id)
        logs = list((await db.execute(log_query)).scalars().all())
        logs_by_workpoint: dict[object, list[DailyLog]] = defaultdict(list)
        for log in logs:
            logs_by_workpoint[log.workpoint_id].append(log)

        rendered = []
        total_target_value = total_actual_value = 0.0
        has_target_value = False
        target_by_unit: dict[str, float] = defaultdict(float)
        actual_by_unit: dict[str, float] = defaultdict(float)
        for task in tasks:
            task_start = max(start, task.week_start)
            task_end = min(end, _week_end(task.week_start))
            relevant_logs = [log for log in logs_by_workpoint.get(task.workpoint_id, []) if task_start <= log.date <= task_end]
            rendered_task = ProductionCockpitService._render_task(task, relevant_logs, today)
            rendered.append(rendered_task)
            target_by_unit[task.quantity_unit] += rendered_task["target_quantity"]
            if rendered_task["actual_quantity"] is not None:
                actual_by_unit[task.quantity_unit] += rendered_task["actual_quantity"]
            if rendered_task["target_output_value"] is not None:
                has_target_value = True
                total_target_value += rendered_task["target_output_value"]
            total_actual_value += rendered_task["actual_output_value"]
        return await ProductionCockpitService._summary_contract(
            db=db, project_id=project_id, workpoint_id=workpoint_id, start=start, end=end, rendered=rendered,
            target_by_unit=target_by_unit, actual_by_unit=actual_by_unit,
            target_value=total_target_value if has_target_value else None,
            actual_value=total_actual_value,
        )

    @staticmethod
    async def _get_task(plan_id: str, db: AsyncSession) -> WeeklyPlanTask:
        result = await db.execute(select(WeeklyPlanTask).where(WeeklyPlanTask.id == plan_id))
        task = result.scalar_one_or_none()
        if not task:
            raise NotFoundException("周计划任务不存在")
        return task

    @staticmethod
    async def _validate_workpoint(project_id: str, workpoint_id: str, db: AsyncSession) -> Workpoint:
        workpoint = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("WBS/清单项不存在")
        if str(workpoint.project_id) != str(project_id):
            raise ValidationException("计划任务的 WBS/清单项不属于当前项目")
        return workpoint

    @staticmethod
    async def _validate_summary_workpoint(
        project_id: Optional[str], workpoint_id: str, db: AsyncSession,
    ) -> Workpoint:
        """校验汇总筛选项，防止跨项目分项被作为统计口径。"""
        workpoint = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分项不存在")
        if project_id and str(workpoint.project_id) != str(project_id):
            raise ValidationException("分项不属于当前项目")
        return workpoint

    @staticmethod
    async def _task_to_dict(task: WeeklyPlanTask, db: AsyncSession) -> dict:
        # AsyncSession 下禁止由属性访问触发隐式 lazy-load；统一显式查询。
        workpoint = (await db.execute(select(Workpoint).where(Workpoint.id == task.workpoint_id))).scalar_one_or_none()
        return {
            "id": str(task.id), "project_id": str(task.project_id), "workpoint_id": str(task.workpoint_id),
            "workpoint_name": workpoint.name if workpoint else None,
            "workpoint_code": workpoint.code if workpoint else None,
            "week_start": task.week_start.isoformat(), "week_end": _week_end(task.week_start).isoformat(),
            "name": task.name, "description": task.description,
            "target_quantity": _float(task.target_quantity), "quantity_unit": task.quantity_unit,
            "unit_price": _float(task.unit_price, 2) if task.unit_price is not None else None,
            "target_output_value": _planned_value(task), "owner_name": task.owner_name,
            "created_by": str(task.created_by) if task.created_by else None,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        }

    @staticmethod
    def _render_task(task: WeeklyPlanTask, logs: list[DailyLog], today: date) -> dict:
        target_quantity = _float(task.target_quantity)
        matching_logs = [log for log in logs if _same_unit(log.quantity_unit, task.quantity_unit)]
        mismatched_logs = [log for log in logs if log.quantity_done is not None and not _same_unit(log.quantity_unit, task.quantity_unit)]
        actual_quantity = round(sum(_float(log.quantity_done) for log in matching_logs), 3) if matching_logs else None
        actual_output = round(sum(_float(log.daily_output_value, 2) for log in logs), 2)
        target_output = _planned_value(task)
        quantity_rate = round(actual_quantity / target_quantity * 100, 1) if actual_quantity is not None and target_quantity > 0 else None
        output_rate = round(actual_output / target_output * 100, 1) if target_output and target_output > 0 else None
        task_end = _week_end(task.week_start)
        achieved = (quantity_rate is not None and quantity_rate >= 100) or (output_rate is not None and output_rate >= 100)
        if achieved:
            status = "on_track"
        elif not logs:
            status = "behind" if today > task_end else "not_started"
        else:
            status = "behind" if today > task_end else "at_risk"

        evidence_logs, evidence_images, image_seen = [], [], set()
        for log in sorted(logs, key=lambda item: item.date, reverse=True):
            image_items = []
            for assoc in log.images:
                image = assoc.image
                if not image:
                    continue
                image_data = {
                    "id": str(image.id), "original_filename": image.original_filename,
                    "file_path": image.file_path, "thumbnail_path": image.thumbnail_path,
                    "capture_time": image.capture_time.isoformat() if image.capture_time else None,
                    "recognition_status": image.recognition_status.value if image.recognition_status else None,
                }
                image_items.append(image_data)
                if image_data["id"] not in image_seen:
                    image_seen.add(image_data["id"])
                    evidence_images.append(image_data)
            evidence_logs.append({
                "id": str(log.id), "date": log.date.isoformat(), "completion": log.completion,
                "quantity_done": _float(log.quantity_done) if log.quantity_done is not None else None,
                "quantity_unit": log.quantity_unit,
                "daily_output_value": _float(log.daily_output_value, 2) if log.daily_output_value is not None else None,
                "image_count": len(image_items), "images": image_items,
            })
        return {
            "id": str(task.id), "project_id": str(task.project_id), "workpoint_id": str(task.workpoint_id),
            "workpoint_name": task.workpoint.name if task.workpoint else None,
            "workpoint_code": task.workpoint.code if task.workpoint else None,
            "name": task.name, "week_start": task.week_start.isoformat(), "week_end": task_end.isoformat(),
            "owner_name": task.owner_name, "target_quantity": target_quantity, "quantity_unit": task.quantity_unit,
            "actual_quantity": actual_quantity, "quantity_variance": round(actual_quantity - target_quantity, 3) if actual_quantity is not None else None,
            "quantity_completion_rate": quantity_rate, "target_output_value": target_output,
            "actual_output_value": actual_output, "output_variance": round(actual_output - target_output, 2) if target_output is not None else None,
            "output_completion_rate": output_rate, "fulfillment_status": status,
            "unmatched_quantity_log_count": len(mismatched_logs),
            "evidence": {"daily_logs": evidence_logs, "images": evidence_images},
        }

    @staticmethod
    async def _summary_contract(
        db: AsyncSession, project_id: Optional[str], workpoint_id: Optional[str], start: date, end: date, rendered: list[dict],
        target_by_unit: dict[str, float], actual_by_unit: dict[str, float], target_value: Optional[float], actual_value: float,
    ) -> dict:
        """将内部详情转换为前端 ``ProductionCockpitSummary`` 的稳定契约。"""
        units = sorted(target_by_unit)
        single_unit = units[0] if len(units) == 1 else None
        # 多计量单位不能相加；前端应显示「—」而不是把 m³、t、m 混成一个数字。
        planned_quantity = round(target_by_unit[single_unit], 3) if single_unit else None
        actual_quantity = None
        if single_unit and any(task["actual_quantity"] is not None for task in rendered):
            actual_quantity = round(actual_by_unit.get(single_unit, 0.0), 3)
        completion_rate = None
        if planned_quantity and actual_quantity is not None:
            completion_rate = round(actual_quantity / planned_quantity * 100, 1)
        elif target_value and target_value > 0:
            completion_rate = round(actual_value / target_value * 100, 1)
        variance_rate = round(completion_rate - 100, 1) if completion_rate is not None else None

        workpoint_query = select(func.sum(Workpoint.output_value))
        # 产值口径：只计已发布（已批准）的日报
        log_query = select(func.sum(DailyLog.daily_output_value)).where(
            DailyLog.output_value_published_at.isnot(None)
        )
        if project_id:
            workpoint_query = workpoint_query.where(Workpoint.project_id == project_id)
            log_query = log_query.where(DailyLog.project_id == project_id)
        if workpoint_id:
            workpoint_query = workpoint_query.where(Workpoint.id == workpoint_id)
            log_query = log_query.where(DailyLog.workpoint_id == workpoint_id)
        contract_value = (await db.execute(workpoint_query)).scalar_one_or_none()
        completed_value = (await db.execute(log_query)).scalar_one_or_none()
        completed_value_float = _float(completed_value, 2)

        variance_tasks = []
        evidence_covered = 0
        on_track = 0
        behind = 0
        for task in rendered:
            evidence = task["evidence"]
            latest_log = evidence["daily_logs"][0] if evidence["daily_logs"] else None
            latest_image = evidence["images"][0] if evidence["images"] else None
            image_count = len(evidence["images"])
            if latest_log and image_count:
                evidence_covered += 1
            status = task["fulfillment_status"]
            if status == "on_track":
                on_track += 1
            if status == "behind":
                behind += 1
            task_completion = task["quantity_completion_rate"]
            if task_completion is None:
                task_completion = task["output_completion_rate"]
            item = {
                "id": task["id"], "workpoint_id": task["workpoint_id"],
                "workpoint_name": task["workpoint_name"] or "未命名分项",
                "wbs_code": task["workpoint_code"], "owner_name": task["owner_name"],
                "quantity_unit": task["quantity_unit"], "planned_quantity": task["target_quantity"],
                "actual_quantity": task["actual_quantity"], "planned_value": task["target_output_value"],
                "actual_value": task["actual_output_value"], "completion_rate": task_completion,
                "variance_rate": round(task_completion - 100, 1) if task_completion is not None else None,
                "status": status,
                "evidence": {
                    "daily_log_id": latest_log["id"] if latest_log else None,
                    "daily_log_date": latest_log["date"] if latest_log else None,
                    "daily_log_status": "submitted" if latest_log else None,
                    "image_count": image_count,
                    "latest_image_id": latest_image["id"] if latest_image else None,
                    "recognition_count": sum(1 for image in evidence["images"] if image["recognition_status"] == "recognized"),
                },
            }
            # 只显示需跟进的任务，避免「偏差清单」掺入正常项。
            if status != "on_track":
                variance_tasks.append(item)

        return {
            "period_start": start.isoformat(), "period_end": end.isoformat(),
            "unit_label": single_unit, "planned_quantity": planned_quantity,
            "actual_quantity": actual_quantity,
            "planned_value": round(target_value, 2) if target_value is not None else None,
            "actual_value": round(actual_value, 2) if rendered else None,
            "completion_rate": completion_rate, "variance_rate": variance_rate,
            "contract_value": _float(contract_value, 2) if contract_value is not None else None,
            "completed_value": completed_value_float if completed_value is not None else None,
            # 已批准日报的产值即可计量；该产品尚未引入支付/计量审批，故不虚构待计量金额。
            "measureable_value": completed_value_float if completed_value is not None else None,
            "pending_measurement_value": None,
            "total_task_count": len(rendered), "on_track_task_count": on_track,
            "behind_task_count": behind,
            "evidence_coverage_rate": round(evidence_covered / len(rendered) * 100, 1) if rendered else None,
            "variance_tasks": variance_tasks,
        }

    @staticmethod
    def _empty_summary(start: date, end: date) -> dict:
        return {
            "period_start": start.isoformat(), "period_end": end.isoformat(), "unit_label": None,
            "planned_quantity": None, "actual_quantity": None, "planned_value": None, "actual_value": None,
            "completion_rate": None, "variance_rate": None, "contract_value": None, "completed_value": None,
            "measureable_value": None, "pending_measurement_value": None, "total_task_count": 0,
            "on_track_task_count": 0, "behind_task_count": 0, "evidence_coverage_rate": None,
            "variance_tasks": [],
        }
