"""Isolated ORM pagination: latest own action, project scope and bounded response."""
import json
from datetime import datetime, timedelta
from uuid import UUID
import pytest
from app.api.issues import mobile_handling_records
from app.models.issue import Issue
from app.models.user import User
from app.models.operation_log import OperationLog
from app.core.exceptions import ForbiddenException
from tests.test_issue_warning_closure import _run


def test_mobile_records_pagination_latest_actor_and_project():
    async def case(db, ids):
        actor = await db.get(User, ids["tech"])
        for n in range(23):
            issue = Issue(project_id=ids["project"], created_by=ids["admin"], title=f"own-{n}")
            db.add(issue); await db.flush()
            for offset in (0, 1):
                db.add(OperationLog(entity_type="issue", entity_id=issue.id,
                    operator_id=actor.id, action="update", remark=json.dumps({"action":"start" if offset else "dispatch"}),
                    created_at=datetime(2026,10,1)+timedelta(minutes=n,seconds=offset)))
        stranger = Issue(project_id=ids["project"], created_by=ids["admin"], title="other actor")
        db.add(stranger); await db.flush()
        db.add(OperationLog(entity_type="issue",entity_id=stranger.id,operator_id=ids["reviewer"],action="update"))
        await db.commit()
        first = (await mobile_handling_records(UUID(ids["project"]),1,20,db,actor)).data
        second = (await mobile_handling_records(UUID(ids["project"]),2,20,db,actor)).data
        assert first["total"] == 23 and len(first["items"]) == 20 and first["has_more"]
        assert len(second["items"]) == 3 and not second["has_more"]
        assert len({r["issue"]["id"] for r in first["items"]+second["items"]}) == 23
        assert all(r["latest"]["action"]=="start" and r["latest"]["actor_id"]==ids["tech"] for r in first["items"])
        with pytest.raises(ForbiddenException):
            await mobile_handling_records(UUID(ids["other"]),1,20,db,actor)
    _run(case)
