"""054 preservation/rollback and true run/decision concurrency; new random DB on isolated 55439 only."""
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from upgrade_pg_capture import prepare,old_fixture,DSN,TEST_DB
from sqlalchemy import text,select,func
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from alembic import command
from alembic.config import Config
from PIL import Image
from app.config import settings
from app.ai.factory import AIServiceFactory
from app.ai.base_provider import TextCompletion,prepare_multimodal_images
from app.models import User,SiteImage,RecognitionJob,AIObservation,DailyLog,ActualEntry,WeeklyReport
from app.models.issue import Issue
from app.models.ai_run import AIRun
from app.models.image_clue import ImageClueDecision
from app.schemas.image_clue import ImageClueRequest,ImageClueDecisionRequest
from app.services.image_clue_service import ImageClueService
from app.services.ai_run_scheduler import execute
from app.core.exceptions import ConflictException

async def snapshot():
    engine=create_async_engine(DSN)
    async with engine.connect() as db:
        tables=(await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('alembic_version','image_clue_decisions') ORDER BY tablename"))).scalars()
        result={}
        for table in tables:
            result[table]=sorted(json.dumps(dict(row),sort_keys=True,default=str)
                for row in (await db.execute(text(f'SELECT * FROM "{table}"'))).mappings())
    await engine.dispose();return result

class SyntheticProvider:
    model='isolated-image-protocol'
    supports_joint_images=True
    def get_provider_name(self):return 'isolated-image-protocol'
    async def complete_multimodal_result(self,images,prompt,system,**kwargs):
        assert prepare_multimodal_images(images)
        data=json.loads(prompt)
        clue={'category':'quality','check':'visible_crack','description':'合成图中线状区域待核',
            'image_id':data['image']['id'],'evidence_text':'合成像素，仅验证传输',
            'limitations':'不能判定材料强度或现场安全','suggested_check':'由现有岗位核对'}
        return TextCompletion(json.dumps({'clues':[clue]},ensure_ascii=False),None,self.model,'stop')

async def concurrent(project,author):
    engine=create_async_engine(DSN);sessions=async_sessionmaker(engine,expire_on_commit=False)
    root=Path('../../.runtime/upgrade-image-clues-pg')/TEST_DB;root.mkdir(parents=True,exist_ok=True)
    path=root.resolve()/'synthetic.png';Image.new('RGB',(40,30),'gray').save(path)
    settings.UPLOAD_DIR=str(root.resolve());settings.UPLOAD_REFERENCE_ROOT=None
    AIServiceFactory.create_provider=lambda:SyntheticProvider()
    async with sessions() as db:
        image=SiteImage(project_id=project,uploaded_by=author,file_path=str(path),source_kind='synthetic',
            content_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        db.add(image);await db.commit();image_id=str(image.id)
    before=await snapshot()
    request=ImageClueRequest(project_id=project,image_id=image_id,request_id=uuid4().hex,checks=['visible_crack'])
    async def create():
        async with sessions() as db:
            run=await ImageClueService.create(db,request,await db.get(User,author));await db.commit();return str(run.id)
    ids=await asyncio.gather(create(),create());assert ids[0]==ids[1]
    await execute(ids[0],sessions,SyntheticProvider)
    action=ImageClueDecisionRequest(request_id=uuid4().hex,decision='confirm',title='合成人工核对后登记',risk_level='medium')
    async def decide(body):
        async with sessions() as db:
            try:
                value=await ImageClueService.decide(db,ids[0],0,body,await db.get(User,author));await db.commit();return value
            except ConflictException:await db.rollback();return 'conflict'
    values=await asyncio.gather(decide(action),decide(action));assert values[0]==values[1] and values[0]!='conflict'
    assert await decide(action.model_copy(update={'request_id':uuid4().hex}))=='conflict'
    async with sessions() as db:
        for model in (AIRun,RecognitionJob,AIObservation,ImageClueDecision,Issue):assert await db.scalar(select(func.count()).select_from(model))==1
        for model in (DailyLog,ActualEntry,WeeklyReport):assert await db.scalar(select(func.count()).select_from(model))==1
        run=await db.get(AIRun,ids[0]);assert run.state=='succeeded' and run.usage is None
        obs=(await db.execute(select(AIObservation))).scalar_one();assert obs.status.value=='pending' and obs.daily_log_id is None
        view=await ImageClueService.view(db,ids[0],await db.get(User,author));assert view['decisions'][0]==values[0]
        assert len(await ImageClueService.list(db,project,image_id,await db.get(User,author)))==1
    after=await snapshot()
    for table in before:
        if table not in ('ai_runs','recognition_jobs','ai_observations','issues','operation_logs'):
            assert before[table]==after[table],table
    await engine.dispose()
    return {'same_key_run_concurrent':'one run/job','same_key_decision_concurrent':'one Issue/decision; same durable receipt',
        'second_key':'409','original_observation':'pending; unchanged; no diary/ledger publication','original_fact_report_rows':'identical',
        'provider':'local synthetic protocol; no external model','database':TEST_DB,'port':55439}

if __name__=='__main__':
    asyncio.run(prepare());config=Config('alembic.ini');command.upgrade(config,'053_clue_disposition')
    fixture=asyncio.run(old_fixture());before=asyncio.run(snapshot())
    command.upgrade(config,'054_image_clues');assert asyncio.run(snapshot())==before
    command.downgrade(config,'053_clue_disposition');assert asyncio.run(snapshot())==before
    command.upgrade(config,'054_image_clues');result=asyncio.run(concurrent(fixture[0],fixture[1]))
    try:command.downgrade(config,'053_clue_disposition')
    except RuntimeError as error:assert '图像线索办理已使用' in str(error)
    else:raise AssertionError('used disposition must be retained')
    async def head():
        engine=create_async_engine(DSN)
        async with engine.connect() as db:value=await db.scalar(text('SELECT version_num FROM alembic_version'))
        await engine.dispose();return value
    assert asyncio.run(head())=='054_image_clues'
    result.update(old_rows_identical=True,empty_downgrade='passed',used_downgrade='refused',schema_after_refusal='054_image_clues',business_database_modified=False)
    output=Path('../../output/upgrade/u09b-image-clues-pg.json');output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
