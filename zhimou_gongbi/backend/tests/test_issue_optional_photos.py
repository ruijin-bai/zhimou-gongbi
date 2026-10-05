"""No-photo closure retains note, independent actor, immutable rounds and context guards."""
import json
import pytest
from sqlalchemy import select
from app.core.exceptions import ValidationException, ForbiddenException
from app.models.operation_log import OperationLog
from tests.test_issue_warning_closure import _run, _create, _action


def test_no_photo_return_and_independent_close_preserve_real_actors_and_prior_round():
    async def case(db, ids):
        issue = await _create(db, ids, discovery_image_id=None)
        iid = issue['id']
        await _action(db, ids, iid, 'dispatch')
        await _action(db, ids, iid, 'start', actor=ids['tech'])
        with pytest.raises(ValidationException):
            await _action(db, ids, iid, 'submit_review', actor=ids['tech'])
        first = await _action(db, ids, iid, 'submit_review', actor=ids['tech'], rectification_note='first handling without files')
        assert first['review_submitted_by'] == ids['tech'] and first['review_submitted_at']
        with pytest.raises(ForbiddenException):
            await _action(db, ids, iid, 'close', actor=ids['tech'], review_note='self closure forbidden')
        returned = await _action(db, ids, iid, 'return', actor=ids['reviewer'], reason='handling still incomplete')
        assert returned['round'] == 2 and returned['review_submitted_by'] is None
        with pytest.raises(ValidationException):
            await _action(db, ids, iid, 'close', actor=ids['reviewer'], review_note='skip resubmission forbidden')
        second = await _action(db, ids, iid, 'submit_review', actor=ids['tech'], rectification_note='second handling without files')
        closed = await _action(db, ids, iid, 'close', actor=ids['reviewer'], review_note='independent on-site review completed')
        assert closed['status'] == 'closed' and closed['round'] == 2
        assert closed['reviewed_by'] == ids['reviewer'] and closed['reviewed_at']
        assert all(closed[key] is None for key in ('discovery_image_id','rectification_image_id','review_image_id'))
        rows = (await db.execute(select(OperationLog).where(OperationLog.entity_type == 'issue', OperationLog.entity_id == iid))).scalars().all()
        details = [json.loads(row.remark) for row in rows]
        assert any(row['after']['rectification_note'] == 'first handling without files' and row['round'] == 1 for row in details)
        assert any(row['after']['rectification_note'] == 'second handling without files' and row['round'] == 2 for row in details)
        assert second['version'] < closed['version']
    _run(case)
