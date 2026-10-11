from tools.lot1_resources import split_counts, BASIS
from app import db
from app.services.role_views import _labor_machinery


def test_split_keeps_rounded_total_and_complement():
    assert split_counts([102, 509]) == [72, 356]
    assert split_counts([41, 257]) == [29, 180]
    assert split_counts([75]) == [53]
    assert split_counts([89]) == [62]
    assert split_counts([0]) == [0]
    assert split_counts([]) == []


def test_home_resources_preserve_allocation_basis(env):
    c = db.connect()
    c.execute("INSERT INTO logs(project_id,author_id,log_date,period,mode,status,content_json,started_at) VALUES (?,?,?,'day','ai','approved',?,?)",
              (env['project_id'],env['users']['tech1'],'2026-10-08',db.dumps({'labor':[{'count':428}], 'machinery':[{'count':53,'status':'运转状态未提供'}], 'resource_allocation':{'basis':BASIS}}),db.now_iso()))
    rows = _labor_machinery(c,env['project_id'],'2026-09-28','2026-10-11')
    assert rows[0]['labor'] == 428 and rows[0]['machinery'] == 53
    assert rows[0]['estimated'] is True and rows[0]['basis'] == BASIS
    assert rows[0]['labor_recorded'] is True and rows[0]['machinery_recorded'] is True
    assert rows[0]['down'] == 0 and rows[0]['machinery_label'] == '进场设备'
    c.execute("INSERT INTO logs(project_id,author_id,log_date,content_json,started_at) VALUES (?,?,?,?,?)",
              (env['project_id'],env['users']['tech1'],'2026-10-09',db.dumps({'machinery':[{'count':0}]}),db.now_iso()))
    missing = _labor_machinery(c,env['project_id'],'2026-10-09','2026-10-09')[0]
    assert missing['labor_recorded'] is False
    assert missing['machinery_recorded'] is True and missing['machinery'] == 0
    c.close()
