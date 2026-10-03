"""负责人反例：网络等待中影像归属改变，冻结输入可留史但不得沿用。"""
import asyncio
from datetime import timedelta

import pytest

from app.models.image import SiteImage
from app.models.project import Project
from app.models.workpoint import Workpoint
from tests.test_archive_http_roundtrip import _run_http
from tests.test_joint_evidence_review import _install, _review


@pytest.mark.parametrize("changed_scope", ["project", "workpoint", "capture_date"])
def test_completed_joint_result_is_stale_after_original_scope_changes(monkeypatch, tmp_path, changed_scope):
    provider = _install(monkeypatch, tmp_path)

    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image["id"]])

        async def change_scope(prepared, context):
            async with factory() as db:
                row = await db.get(SiteImage, image["id"])
                if changed_scope == "project":
                    project = Project(name="合成等待中改变归属", code="SYN-JOINT-LATE-SCOPE")
                    db.add(project)
                    await db.flush()
                    row.project_id = project.id
                elif changed_scope == "workpoint":
                    workpoint = Workpoint(project_id=row.project_id, name="合成另一部位",
                        code="SYN-JOINT-LATE-WP", node_type="subdivision")
                    db.add(workpoint)
                    await db.flush()
                    row.workpoint_id = workpoint.id
                else:
                    row.capture_time -= timedelta(days=1)
                await db.commit()

        provider.hook = change_scope
        result = await _review(request, log)
        assert result["model_status"] == "completed"
        assert len(provider.calls) == 1
        assert not result["current_match"]
        assert not (await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews"))[0]["current_match"]
        assert (await request("tech", "GET", f"/daily-logs/{log['id']}"))["quantity_done"] == log["quantity_done"]

    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
