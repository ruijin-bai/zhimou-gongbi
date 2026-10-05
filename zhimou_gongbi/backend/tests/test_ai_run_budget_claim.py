"""Queued-to-running limits at project midnight; no external model or business DB."""
import asyncio
import json
from datetime import datetime,timedelta
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.ai.factory import AIServiceFactory
from app.ai.base_provider import TextCompletion
from app.schemas.ai_run import AIBudgetUpdate
from app.services.ai_run_service import AIRunService
from app.services.ai_run_scheduler import execute
from tests.test_capture_contract import scenario
from tests.test_capture_ai_contract import request,payload


class Provider:
    model='test-only'
    calls=0
    def get_provider_name(self): return 'test-only'
    async def complete_text_result(self,*args,**kwargs):
        self.calls+=1
        return TextCompletion(json.dumps(payload('完成80方','80','方')),{'total_tokens':123},self.model,'stop')


@pytest.mark.parametrize('change',['disabled','lowered','missing_timezone'])
def test_claim_rechecks_policy_without_call_and_persists_original_receipt(monkeypatch,change):
    provider=Provider();monkeypatch.setattr(AIServiceFactory,'create_provider',lambda:provider)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            data=request(project)
            queued=await AIRunService.create_capture(db,data,author)
            if change=='missing_timezone': project.timezone=None;await db.flush()
            else: await AIRunService.update_budget(db,project.id,AIBudgetUpdate(expected_version=0,
                enabled=change!='disabled',daily_calls=1,daily_reserved_tokens=100000),manager)
            await db.commit()
            await execute(queued.id,async_sessionmaker(db.bind,expire_on_commit=False),lambda:provider)
            await db.refresh(queued)
            assert queued.state=='failed' and queued.error_code==('quota_context_invalid' if change=='missing_timezone' else 'quota_exceeded')
            assert queued.calls_reserved==queued.tokens_reserved==queued.attempts==provider.calls==0
            assert queued.usage is None and queued.output is None and queued.started_at is None
            assert (await AIRunService.create_capture(db,data,author)).id==queued.id
    asyncio.run(run())


def test_lagos_midnight_uses_call_day_and_refuses_overfull_day(monkeypatch):
    import app.services.ai_run_scheduler as scheduler
    provider=Provider();monkeypatch.setattr(AIServiceFactory,'create_provider',lambda:provider)
    # 23:10 UTC is already the next local day in Lagos.
    call_time=datetime(2026,10,5,23,10)
    monkeypatch.setattr(scheduler,'utcnow_naive',lambda:call_time)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            queued=await AIRunService.create_capture(db,request(project),author)
            queued.created_at=datetime(2026,10,5,20)
            await AIRunService.update_budget(db,project.id,AIBudgetUpdate(expected_version=0,
                enabled=True,daily_calls=2,daily_reserved_tokens=100000),manager)
            await db.commit()
            sessions=async_sessionmaker(db.bind,expire_on_commit=False)
            await execute(queued.id,sessions,lambda:provider)
            await db.refresh(queued)
            assert queued.state=='succeeded' and queued.started_at==call_time
            current=await AIRunService.budget(db,project,now=call_time)
            assert current['day']=='2026-10-06' and current['used_calls_or_reservations']==1 and current['reserved_tokens']==123
            old=await AIRunService.budget(db,project,now=datetime(2026,10,5,20))
            assert old['used_calls_or_reservations']==old['reserved_tokens']==0
            another=await AIRunService.create_capture(db,request(project).model_copy(update={'raw_text':'不同原话'}),author)
            another.created_at=datetime(2026,10,5,20,1)
            await db.commit()
            await execute(another.id,sessions,lambda:provider)
            await db.refresh(another)
            assert another.state=='failed' and another.error_code=='quota_exceeded' and provider.calls==1
            assert another.calls_reserved==another.tokens_reserved==0
    asyncio.run(run())
