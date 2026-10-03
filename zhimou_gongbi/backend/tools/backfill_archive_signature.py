"""为历史已批准日报建立留底签名基线（幂等）

## 为什么需要

留底签名是「批准即锁定」——但功能上线前已批准的日报没有签名，会全部显示
`unsigned`。本工具以**当前内容**为基准补建基线，此后任何改动都能被检出。

## 边界（必须说清楚，不能含糊）

回填建立的是**基线**，不是"证明它在过去也没被改过"。
它保证的是：从基线时刻起，内容若发生改变（无论通过系统还是直接改库），
校验都会不一致。

## --rebuild：归一化算法升级后重建基线

哈希归一化算法本身出过缺陷（数值按 Python 类型分别格式化，导致内存对象与
库读回对象算出两个哈希）。算法修正后，**用旧算法签的基线全部失效**，
必须重建。

`--rebuild` 只删除**本工具自己建的基线**（凭 signature_payload 里的
标记识别），绝不触碰人工签署的留底记录 —— 否则重建动作本身就成了篡改。

用法：
    python tools/backfill_archive_signature.py --dry-run   # 先看要签多少
    python tools/backfill_archive_signature.py             # 实际执行
    python tools/backfill_archive_signature.py --rebuild    # 丢弃旧基线后重建
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select  # noqa: E402

from app.database import async_session_factory, init_db  # noqa: E402
from app.models.archive_signature import ArchiveSignature  # noqa: E402
from app.models.daily_log import DailyLog, DailyLogStatus  # noqa: E402
from app.services.archive_service import ArchiveService  # noqa: E402

BASELINE_NOTE = "历史数据基线回填"


async def run(dry_run: bool, rebuild: bool) -> int:
    await init_db()
    async with async_session_factory() as db:
        if rebuild:
            # 只回收"本工具建的基线"：凭载荷里的标记精确识别，人工签名一律保留
            rows = (await db.execute(select(ArchiveSignature))).scalars().all()
            doomed = []
            for sig in rows:
                try:
                    payload = json.loads(sig.signature_payload or "{}")
                except ValueError:
                    continue
                if payload.get("note") == BASELINE_NOTE:
                    doomed.append(sig)
            print(f"[--rebuild] 待回收的旧基线：{len(doomed)} 条（人工签名 0 条受影响）")
            if doomed and not dry_run:
                for sig in doomed:
                    await db.delete(sig)
                await db.flush()
                print("[--rebuild] 旧基线已回收")
            if dry_run and doomed:
                print("（--dry-run：未删除、未写入）")
                return 0

        logs = (await db.execute(
            select(DailyLog).where(DailyLog.status == DailyLogStatus.submitted)
        )).scalars().all()

        to_sign, already = [], 0
        for log in logs:
            latest = await ArchiveService.get_latest(db, "daily_log", str(log.id))
            if latest:
                already += 1
            else:
                to_sign.append(log)

        print(f"已批准日报 {len(logs)} 篇：已有留底 {already} 篇，待建基线 {len(to_sign)} 篇")
        if dry_run:
            for log in to_sign[:5]:
                print(f"  · {log.date} {str(log.id)[:8]}…")
            if len(to_sign) > 5:
                print(f"  … 其余 {len(to_sign) - 5} 篇")
            print("（--dry-run：未写入）")
            return 0

        signed = 0
        for log in to_sign:
            # 基线由系统建立，signed_by 留空（不冒充某人签署）
            await ArchiveService.sign(db, log, None, note=BASELINE_NOTE)
            signed += 1
        await db.commit()
        print(f"已建立留底基线 {signed} 篇")
        return signed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="为历史已批准日报补建留底签名基线")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写入")
    parser.add_argument(
        "--rebuild", action="store_true",
        help="先回收本工具建的旧基线再重建（归一化算法升级后使用）",
    )
    args = parser.parse_args()
    asyncio.run(run(args.dry_run, args.rebuild))
