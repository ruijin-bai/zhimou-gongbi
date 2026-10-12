"""收发文登记（RJ 10-11）：导入 OA 收发文清单时甄别行政类与重复文件；分包岗位只看与本单位有关的。"""
from conftest import login

CSV = """收发文,类型,标题,文档编码,发信方编码,收文单位,发文单位,发文部门,发文人,发文日期,发送时间,发送方式,登记人,收文日期,转文挡
发文,业务联系单,关于加快深层软基处理机械设备进场的通知,CHEC-NG-LDR-ED-FHEC-2026-007,N/A,FHEC,CHEC,工程管理部,郭某,2026-09-01,2026-09-01 17:52:42,E-mail,N/A,N/A,未转换
收文,业务联系单,工程联系单（关于尼日利亚疏港路项目甲供砂供应不足的事宜）,FHEC-LDR-OBD-CHEC-2026-001,X-1,CHEC,FHEC,N/A,N/A,N/A,N/A,E-mail,宋某,2026-08-28,未转换
收文,业务联系单,上报2026年9月桩基施工设备进场计划,FHB-LDR-ED-CHEC-2026-012,LOT1-022,CHEC,FHB,N/A,N/A,N/A,N/A,E-mail,宋某,2026-09-10,未转换
收文,信函,中非综便〔2026〕20号-关于2026年中秋、国庆节放假安排的通知,CA-LDR-CHEC-2026-073,中非综便〔2026〕20号,CHEC,CA,N/A,N/A,N/A,N/A,E-mail,宋某,2026-09-23,未转换
收文,信函,关于传达公司科技部对勘察设计合作方管理工作要求的通知,CA-LDR-CHEC-2026-064,中非工便(2026)23号,CHEC,CA,N/A,N/A,N/A,N/A,E-mail,宋某,2026-09-09,未转换
收文,信函,关于传达公司科技部对勘察设计合作方管理工作要求的通知,CA-LDR-CHEC-2026-067,中非工便(2026)23号-0910,CHEC,CA,N/A,N/A,N/A,N/A,E-mail,宋某,2026-09-10,未转换
"""


def test_import_curates_and_scopes(env):
    pm = login("pm")
    r = pm.post("/api/doc-register/import", files={"file": ("table_1.xls", CSV.encode("utf-8-sig"), "text/csv")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["kept"] == 4 and {x["why"] for x in j["skipped"]} == {"公司行政类通知，与项目执行无关", "同一文件重发"}
    items = pm.get("/api/doc-register").json()["items"]
    by = {x["code"]: x for x in items}
    assert by["CHEC-NG-LDR-ED-FHEC-2026-007"]["action"] == "已发出" and by["CHEC-NG-LDR-ED-FHEC-2026-007"]["direction"] == "out"
    assert by["FHEC-LDR-OBD-CHEC-2026-001"]["action"] == "需办理" and by["FHB-LDR-ED-CHEC-2026-012"]["category"] == "进度设备"
    # 再导一次不重复
    pm.post("/api/doc-register/import", files={"file": ("t.csv", CSV.encode("utf-8"), "text/csv")})
    assert len(pm.get("/api/doc-register").json()["items"]) == 4
    assert login("tech1").post("/api/doc-register/import", files={"file": ("t.csv", CSV.encode(), "text/csv")}).status_code == 403
