"""Independent app event loops must not cancel/gather each other's AI work."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading

from app.services import ai_run_scheduler as service


def test_overlapping_event_loops_stop_only_their_own_workers(monkeypatch):
    started=threading.Event();release=threading.Event();stopped=[]

    async def scheduler(workers):
        label=threading.current_thread().name
        worker=asyncio.create_task(asyncio.Event().wait())
        workers.add(worker)
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(label)

    monkeypatch.setattr(service,'scheduler',scheduler)

    async def first():
        service.start_ai_run_scheduler()
        await asyncio.sleep(0)
        started.set()
        while not release.is_set(): await asyncio.sleep(.01)
        assert not stopped, 'another loop stopped this live application'
        await service.stop_ai_run_scheduler()
        await service.stop_ai_run_scheduler()  # shutdown remains idempotent

    async def second():
        service.start_ai_run_scheduler()
        service.start_ai_run_scheduler()  # no duplicate within this loop
        await asyncio.sleep(0)
        await service.stop_ai_run_scheduler()
        assert stopped==[threading.current_thread().name]
        stopped.clear()

    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='other-app') as pool:
        future=pool.submit(asyncio.run,first())
        try:
            assert started.wait(5)
            asyncio.run(second())
        finally:
            release.set()
        future.result(timeout=5)
    assert len(stopped)==1 and stopped[0].startswith('other-app')
