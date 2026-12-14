"""按 RJ 2026-10-11 确认的 LOT1:LOT2=7:3 分摊原日报资源；默认只预览。"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASIS = "按用户确认比例估算：LOT1 70%，LOT2 30%；设备为进场设备，不代表当日运转台数"


def split_counts(counts):
    """总数四舍五入，分项按最大余数分配；LOT2 保留余量，不丢整数。"""
    exact = [Decimal(str(n)) * Decimal("0.7") for n in counts]
    target = int(sum(exact, Decimal(0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    result = [int(n) for n in exact]
    order = sorted(range(len(exact)), key=lambda i: exact[i] - result[i], reverse=True)
    for i in order[:target - sum(result)]:
        result[i] += 1
    return result


def run(apply=False):
    from app.db import audit, connect, dumps, loads, now_iso, one, tx
    from app.config import settings

    from app import storage
    if settings.db_path.resolve() != (storage.folder("real") / "zhimou.db").resolve():
        raise RuntimeError("拒绝：不是指定正式库")
    c = connect()
    project = one(c, "SELECT id FROM projects WHERE code='CHEC/NG/2025/006'")
    actor = one(c, "SELECT id FROM users WHERE username='bairuijin2' AND project_id=? AND role='eng_sup'", (project['id'],))
    if not actor:
        raise RuntimeError("缺少授权代录账号")
    changes = []
    for r in c.execute("""SELECT x.id,x.sha256,x.parsed_json,l.id log_id,l.content_json,l.log_date
        FROM xlsx_imports x JOIN logs l ON l.id=x.log_id
        WHERE x.project_id=? AND l.project_id=x.project_id AND x.confirmed_at IS NOT NULL
        AND l.status='approved' ORDER BY x.id""", (project['id'],)):
        p, content = loads(r['parsed_json'], {}), loads(r['content_json'], {})
        if content.get('resource_allocation', {}).get('import_id') == r['id']:
            continue
        if content.get('labor') or content.get('machinery'):
            raise RuntimeError(f"日志 {r['log_id']} 已有资源记录，拒绝覆盖")
        staff = [(key, label, p.get(key)) for key, label in [('staff_cn','中方人员'),('staff_local','属地员工')] if p.get(key) is not None]
        original = [x[2] for x in staff]
        allocated = split_counts(original)
        equipment = p.get('equipment_count')
        machines = split_counts([equipment])[0] if equipment is not None else None
        content['labor'] = [{'trade': label, 'count': n, 'sources': ['xlsx', 'user_ratio_20261011']} for (_, label, _), n in zip(staff, allocated)]
        content['machinery'] = [] if machines is None else [{'name': '进场设备（按比例估算）', 'count': machines, 'status': '运转状态未提供', 'sources': ['xlsx', 'user_ratio_20261011']}]
        content['resource_allocation'] = {'import_id': r['id'], 'sha256': r['sha256'], 'ratio': 0.7,
            'basis': BASIS, 'confirmed_by': actor['id'], 'confirmed_at': now_iso(),
            'original_staff': dict((x[0], x[2]) for x in staff), 'original_equipment': equipment,
            'lot2_staff': dict((x[0], x[2]-n) for x, n in zip(staff, allocated)),
            'lot2_equipment': None if equipment is None else equipment-machines}
        content['notes'] = (content.get('notes') or '') + '\n' + BASIS + '；原日报总数保留在分摊依据中。'
        changes.append((r['log_id'], content, {'date': r['log_date'], 'labor': sum(allocated) if staff else None, 'equipment': machines}))
    report = {'applied': apply, 'basis': BASIS, 'logs': len(changes), 'latest': [x[2] for x in changes if x[2]['date']=='2026-10-08']}
    if apply and changes:
        folder = settings.data_dir / 'exports' / ('lot1_resources_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
        folder.mkdir(parents=True)
        with sqlite3.connect(folder / 'before.db.bak') as backup:
            c.backup(backup)
            if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('备份校验失败')
        with tx(c):
            for log_id, content, _ in changes:
                c.execute('UPDATE logs SET content_json=?,version=version+1 WHERE id=?', (dumps(content), log_id))
                audit(c, actor['id'], 'lot1.resources.allocate', f'log:{log_id}', dumps(content['resource_allocation']))
        (folder / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        report['backup_directory'] = str(folder)
    c.close()
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    print(json.dumps(run(parser.parse_args().apply), ensure_ascii=False))
