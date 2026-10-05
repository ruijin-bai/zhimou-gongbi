"""为演示场景②追加一张"今日巡查"仿真隐患照片（明确标识 synthetic；只用于仿真项目）。

用法（backend 目录）：python -m tools.siteloop_sim.demo_photo --project LEKKI-LOT1-SIM --uploader sim_field1
同一照片被安全员处置后不会重复产生建议（这是产品行为），所以每次演示前追加一张新照片。
"""
import argparse
import asyncio
import random
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select  # noqa: E402


async def main(args):
    from app.config import settings
    from app.database import async_session_factory
    from app.models.project import Project
    from app.models.user import User
    from app.models.workpoint import NodeType, Workpoint
    from app.services.siteloop import sim_images
    if not args.project.endswith("-SIM"):
        raise SystemExit("只允许向仿真项目（编码以 -SIM 结尾）追加演示照片")
    async with async_session_factory() as db:
        project = (await db.execute(select(Project).where(Project.code == args.project))).scalar_one()
        user = (await db.execute(select(User).where(User.username == args.uploader))).scalar_one()
        section = (await db.execute(select(Workpoint).where(Workpoint.project_id == project.id, Workpoint.node_type == NodeType.division)
                                    .order_by(Workpoint.code))).scalars().first()
        hazard = random.choice(sim_images.HAZARD_LIBRARY[:3])
        img = await sim_images.store_sim_image(
            db, project_id=project.id, uploaded_by=user.id, upload_dir=settings.UPLOAD_DIR,
            title=f"{section.name} 今日巡查", subtitle=f"{datetime.now():%Y-%m-%d %H:%M} 待分析（仿真）", process_group="excavation",
            capture_time=datetime.utcnow(), workpoint_id=section.id, hazards=[hazard],
            equipment=[{"name": "挖掘机", "count_in_this_photo": 1}], seed=random.randint(1, 10**6),
            remark="演示场景②：待安全巡检员分析（仿真照片）")
        await db.commit()
        print(f"已追加仿真隐患照片 {img.id}（{hazard['description']}）")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="LEKKI-LOT1-SIM")
    ap.add_argument("--uploader", default="sim_field1")
    asyncio.run(main(ap.parse_args()))
