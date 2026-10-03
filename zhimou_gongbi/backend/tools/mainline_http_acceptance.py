"""Five-role real HTTP workflow in the newly owned M11 container only.

All accounts, photographs and field facts are synthetic acceptance fixtures.
No external AI, production URLs, credentials or business uploads are used.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import uuid
import zipfile

import httpx
from PIL import Image


def run():
    root = Path(os.environ["ZHIMOU_TEST_RUNTIME_ROOT"]).resolve()
    base = os.environ["ZHIMOU_HTTP_ACCEPTANCE_URL"]
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{2,5}", base) or not root.name.startswith("mainline-pg-"):
        raise RuntimeError("HTTP acceptance requires this owned loopback container/run")
    restored = os.environ.get("ZHIMOU_HTTP_ACCEPTANCE_RESTORED") == "1"
    evidence = {"kind": "synthetic_real_http_container", "restored": restored, "cases": [], "ids": {}}
    identities, tokens = {}, {}
    client = httpx.Client(base_url=base + "/api/v1", timeout=60)

    def request(role, method, path, *, expect=200, **kwargs):
        response = client.request(method, path, headers={"Authorization": "Bearer " + tokens[role]}, **kwargs)
        if response.status_code != expect:
            body = response.text[:1500]
            for token in tokens.values():
                body = body.replace(token, "[synthetic-token-redacted]")
            raise RuntimeError(f"{role} {method} {path}: expected {expect}, got {response.status_code}: {body}")
        evidence["cases"].append({"role": role, "method": method, "path": path, "status": expect})
        if expect >= 400:
            return response
        if "json" in response.headers.get("content-type", ""):
            body = response.json()
            if body.get("code", 200) not in (0, 200, 201):
                raise RuntimeError(f"{method} {path}: application code {body.get('code')}")
            return body.get("data", body)
        return response

    def number(value):
        return Decimal(str(value))

    def checkpoint(name):
        evidence["last_verified"] = name
        (root / ("http-restored.json" if restored else "http-workflow.json")).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"http_checkpoint": name, "cases": len(evidence["cases"])}), flush=True)

    try:
        for role, username, password in [("admin", "admin", "admin123"), ("tech", "technician", "tech123"),
                ("pm", "manager", "mgr123"), ("manager", "leader", "leader123"), ("docs", "docs", "docs123")]:
            response = client.post("/auth/login", json={"username": username, "password": password})
            if response.status_code != 200:
                raise RuntimeError("synthetic fixture account login failed: " + role)
            tokens[role] = response.json()["data"]["access_token"]
            identities[role] = request(role, "GET", "/auth/me")

        if restored:
            previous = json.loads((root / "http-workflow.json").read_text(encoding="utf-8"))
            ids = evidence["ids"] = previous["ids"]
            task = request("docs", "GET", "/ledger/task-center", params={"project_id": ids["project"]})
            row = next(row for row in task["items"] if row["work_task_id"] == ids["task"])
            assert number(row["actual_total"]) == 0, row
            old = request("docs", "GET", "/reports/weekly/" + ids["report"])
            new = request("docs", "GET", "/reports/weekly/" + ids["corrected_report"])
            assert number(old["total_quantity"]) == 10 and number(new["total_quantity"]) == 0
            assert new["revision_of_id"] == old["id"] and new["revision_number"] == 2
            check = request("docs", "GET", "/reports/weekly/" + ids["corrected_report"] + "/integrity")
            assert check["verdict"] == "intact", check
            issue = request("tech", "GET", "/issues/" + ids["issue"])
            assert issue["round"] == 2 and issue["status"] == "rectifying", issue
            inbox = request("tech", "GET", "/warnings/inbox/messages", params={"project_id": ids["project"]})
            message = next(row for row in inbox["items"] if row["id"] == ids["message"])
            assert message["read_at"] is not None
            photo = request("docs", "GET", "/images/" + ids["image"] + "/file")
            assert hashlib.sha256(photo.content).hexdigest() == ids["image_sha256"]
            checkpoint("restored ledger/report/original image/Issue round/inbox readback")
            evidence["status"] = "passed"
            checkpoint("complete")
            return

        projects = request("admin", "GET", "/projects")
        project = next(row for row in projects if row["code"] == "IBETO-2024")
        foreign = next(row for row in projects if row["code"] == "SYNTHETIC-PG-FOREIGN")
        pid, tag = project["id"], uuid.uuid4().hex[:12]
        ids = evidence["ids"]
        ids["project"] = pid
        today = datetime.now(timezone.utc).date()
        week = today - timedelta(days=today.weekday())
        wp = request("admin", "POST", "/workpoints", json={"project_id": pid, "node_type": "subdivision",
            "code": "M11-" + tag, "name": "Synthetic container workpoint " + tag})
        ids["workpoint"] = wp["id"]
        payload = {"project_id": pid, "workpoint_id": wp["id"], "process_code": "M11-" + tag,
            "process_name": "合成填筑", "unit": "m3", "target_quantity": 100,
            "unit_price": 2.5, "currency": "NGN", "price_basis": "Synthetic BOQ / " + tag}
        task = request("manager", "POST", "/ledger/tasks", json=payload)
        ids["task"] = task["id"]
        request("pm", "POST", "/ledger/tasks", json=payload, expect=403)
        request("tech", "GET", "/ledger/task-center", params={"project_id": foreign["id"]}, expect=403)
        request("docs", "POST", "/reports/weekly/generate", json={"project_id": pid, "week_start": week.isoformat()}, expect=403)
        checkpoint("roles and project boundary")

        raw = ("%T\tTASK\n%F\ttask_id\tproj_id\ttask_code\ttask_name\ttarget_start_date\ttarget_end_date\tclndr_id\ttarget_drtn_hr_cnt\n"
            f"%R\t1\t1\tSYN-01\t合成计划\t{week} 08:00\t{today} 17:00\t1\t40\n%E\tTASK\n"
            "%T\tCALENDAR\n%F\tclndr_id\tclndr_name\tday_hr_cnt\tclndr_data\n%R\t1\tSynthetic calendar\t8\tSynthetic unparsed schedule\n%E\tCALENDAR\n")
        imported = request("manager", "POST", "/p6/imports", expect=201, data={"project_id": pid},
            files={"file": ("synthetic-" + tag + ".xer", raw.encode("utf-8"), "application/octet-stream")})
        ids["import"] = imported.get("import_id") or imported["id"]
        plans = request("manager", "GET", "/p6/tasks", params={"project_id": pid, "import_id": ids["import"]})
        plan = plans[0]
        ids["plan"] = plan["id"]
        request("manager", "POST", "/ledger/plan-mappings", json={"work_task_id": task["id"], "p6_task_id": plan["id"], "allocation_ratio": 1, "note": "合成明确分配"})
        network = request("pm", "GET", f"/p6/imports/{ids['import']}/network", params={"project_id": pid})
        assert network, "source calendar must remain available"
        checkpoint("P6 import and explicit task bridge")

        def photo(index):
            stream = io.BytesIO()
            Image.new("RGB", (16, 16), (40 * index, 20, 80)).save(stream, format="PNG")
            binary = stream.getvalue()
            uploaded = request("tech", "POST", "/images/upload", data={"project_id": pid, "workpoint_id": wp["id"],
                "capture_method": "phone", "capture_time": today.isoformat() + "T10:00:00Z",
                "remark": "SYNTHETIC ACCEPTANCE IMAGE ONLY", "idempotency_key": "m11-" + tag + "-" + str(index)},
                files=[("files", ("synthetic-" + str(index) + ".png", binary, "image/png"))])
            row = uploaded[0]
            return row["id"], hashlib.sha256(binary).hexdigest()
        image, image_hash = photo(1)
        ids.update(image=image, image_sha256=image_hash)
        log = request("tech", "POST", "/daily-logs", json={"date": today.isoformat(), "workpoint_id": wp["id"],
            "work_task_id": task["id"], "process": "合成填筑", "completion": "合成计量实绩10方", "personnel_count": 2,
            "machinery_count": 1, "quantity_done": 10, "quantity_unit": "m3", "image_ids": [image]})
        ids["log"] = log["id"]
        request("tech", "GET", f"/daily-logs/{log['id']}/readiness")
        request("tech", "POST", f"/daily-logs/{log['id']}/submit")
        approved = request("pm", "POST", f"/daily-logs/{log['id']}/approve", json={"expected_version": log["version"]})
        assert approved.get("actual_entry_id"), "normal approval must release immutable ledger"
        ids["entry"] = approved["actual_entry_id"]
        # Compare only this run's synthetic record across the real HTTP commit.
        # A same-session unit check cannot catch a post-commit hash drift.
        from types import SimpleNamespace
        from app.services.archive_service import build_payload, payload_hash
        persisted = request("docs", "GET", f"/daily-logs/{log['id']}")
        before_payload = build_payload(SimpleNamespace(**approved), [image])
        after_payload = build_payload(SimpleNamespace(**persisted), [image])
        (root / "synthetic-daily-signature-roundtrip.json").write_text(json.dumps({
            "signed_sha256": approved["signature"]["sha256"],
            "approval_payload_sha256": payload_hash(before_payload),
            "persisted_payload_sha256": payload_hash(after_payload),
            "changed_fields": {key: {"approval": before_payload["fields"].get(key),
                "persisted": after_payload["fields"].get(key)} for key in before_payload["fields"]
                if before_payload["fields"].get(key) != after_payload["fields"].get(key)},
            "approval_payload": before_payload, "persisted_payload": after_payload,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        verification = request("docs", "GET", f"/daily-logs/{log['id']}/verification")
        assert verification["status"] == "intact", verification
        center = request("docs", "GET", "/ledger/task-center", params={"project_id": pid})
        row = next(row for row in center["items"] if row["work_task_id"] == task["id"])
        assert number(row["actual_total"]) == 10 and len(row["plans"]) == 1, row
        assets = request("docs", "GET", "/data-assets/overview", params={"project_id": pid, "workpoint_id": wp["id"]})
        assert number(assets["ledger"]["total_amount"]) == 25 and assets["ledger"]["currency"] == "NGN", assets["ledger"]
        variance = request("pm", "GET", "/p6/variance", params={"project_id": pid, "import_id": ids["import"], "as_of": today.isoformat()})
        row = next(row for row in variance["items"] if row["p6_task_id"] == plan["id"])
        assert number(row["actual_quantity"]) == 10 and number(row["actual_value"]) == 25, row
        checkpoint("normal upload, daily review and shared statistics")

        report = request("pm", "POST", "/reports/weekly/generate", json={"week_start": week.isoformat(), "workpoint_id": wp["id"]})
        ids["report"] = report["id"]
        assert number(report["total_quantity"]) == 10 and number(report["total_output_value"]) == 25
        integrity = request("docs", "GET", f"/reports/weekly/{report['id']}/integrity")
        assert integrity["verdict"] == "intact", integrity
        request("pm", "POST", f"/reports/weekly/{report['id']}/submit")
        pack = request("docs", "GET", f"/reports/weekly/{report['id']}/evidence-pack")
        with zipfile.ZipFile(io.BytesIO(pack.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["schema_version"] == 2 and manifest["integrity"]["verdict"] == "intact", manifest["integrity"]
            assert any(row["source_kind"] == "actual_entry" for row in manifest["sources"])
            for item in manifest["file_mapping"]:
                if item.get("packaged"):
                    assert hashlib.sha256(archive.read(item["archive_path"])).hexdigest() == item["sha256"]
        ids["manifest_sha256"] = hashlib.sha256(pack.content).hexdigest()
        checkpoint("frozen report, submit and full evidence package")

        owners = request("tech", "GET", "/issues/owners", params={"project_id": pid})
        assert any(row["id"] == identities["tech"]["id"] for row in owners)
        assert all(row["role"] != "documenter" for row in owners)
        issue = request("tech", "POST", "/issues", json={"project_id": pid, "workpoint_id": wp["id"],
            "work_task_id": task["id"], "owner_id": identities["tech"]["id"], "discovery_image_id": image,
            "title": "合成整改 " + tag, "category": "quality"})
        ids["issue"] = issue["id"]
        def transition(role, action, **extra):
            return request(role, "POST", f"/issues/{issue['id']}/transition",
                json={"action": action, "expected_version": issue["version"], **extra})
        issue = transition("pm", "dispatch", owner_id=identities["tech"]["id"])
        stale = issue["version"] - 1
        request("pm", "POST", f"/issues/{issue['id']}/transition", expect=409,
            json={"action": "start", "expected_version": stale})
        issue = transition("tech", "start")
        rectification, _ = photo(2)
        issue = transition("tech", "submit_review", rectification_note="合成整改完成", rectification_image_id=rectification)
        review, _ = photo(3)
        request("tech", "POST", f"/issues/{issue['id']}/transition", expect=403,
            json={"action": "close", "expected_version": issue["version"], "review_note": "self review rejected", "review_image_id": review})
        issue = transition("pm", "close", review_note="合成独立复查", review_image_id=review)
        issue = transition("pm", "reopen", reason="合成重开保留第一轮")
        assert issue["round"] == 2 and issue["status"] == "rectifying", issue
        history = request("tech", "GET", f"/issues/{issue['id']}/history")
        assert history and "reopen" in json.dumps(history), history
        inbox = request("tech", "GET", "/warnings/inbox/messages", params={"project_id": pid})
        message = next(row for row in inbox["items"] if row["payload"].get("issue_id") == issue["id"])
        ids["message"] = message["id"]
        request("tech", "POST", f"/warnings/inbox/messages/{message['id']}/read", params={"project_id": pid})
        request("tech", "POST", f"/warnings/inbox/messages/{message['id']}/read", params={"project_id": pid})
        request("docs", "POST", f"/warnings/inbox/messages/{message['id']}/read", params={"project_id": pid}, expect=403)
        checkpoint("owner discovery, independent review, reopen, own inbox")

        mapped = request("manager", "POST", "/provenance/sources", params={"project_id": pid}, json={
            "source_system": "BOQ", "external_id": "SYN-" + tag, "source_version": "synthetic-v1",
            "target_type": "work_task", "target_id": task["id"], "confirmed": True,
            "expected_revision": 0, "note": "合成来源身份，仅出处治理"})
        request("manager", "POST", "/provenance/sources", params={"project_id": pid}, expect=409, json={
            "source_system": "BOQ", "external_id": "SYN-" + tag, "source_version": "synthetic-v1",
            "target_type": "work_task", "target_id": task["id"], "confirmed": True,
            "expected_revision": 0, "note": "stale source governance"})
        assert mapped["mapping"]["governance_revision"] == 1, mapped
        after_rectification = request("docs", "GET", f"/daily-logs/{log['id']}")
        assert [row["id"] for row in after_rectification["images"]] == [image], "Later rectification uploads must not change approved diary evidence"
        verification = request("docs", "GET", f"/daily-logs/{log['id']}/verification")
        assert verification["status"] == "intact", verification
        correction = request("pm", "POST", f"/daily-logs/{log['id']}/correct-approval", json={"reason": "合成批准撤回并冲正"})
        impacts = correction["correction"]["report_impacts"]
        created = [item for impact in impacts for item in impact["created_revisions"]]
        assert len(created) == 1, impacts
        ids["corrected_report"] = created[0]["new_revision_id"]
        newer = request("docs", "GET", "/reports/weekly/" + ids["corrected_report"])
        older = request("docs", "GET", "/reports/weekly/" + ids["report"])
        assert number(newer["total_quantity"]) == 0 and number(newer["total_output_value"]) == 0
        assert number(older["total_quantity"]) == 10 and number(older["total_output_value"]) == 25
        integrity = request("docs", "GET", f"/reports/weekly/{newer['id']}/integrity")
        assert integrity["verdict"] == "intact", integrity
        request("pm", "POST", f"/reports/weekly/{newer['id']}/submit")
        checkpoint("normal approval withdrawal and new frozen revision")
        evidence["status"] = "passed"
        checkpoint("complete")
    finally:
        client.close()


if __name__ == "__main__":
    run()
