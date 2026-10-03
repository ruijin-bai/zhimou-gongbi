"""Loopback-only controlled OpenAI chat protocol, not a real model.

Root explicitly starts this server after the synthetic fixture. Actual product
OpenAIProvider sends requests here; no business API response is intercepted.
Modes can be changed through authenticated POST /__control; receipts are
append-only and preserve rejected attempts without logging tokens or image bytes.
"""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import threading
from datetime import datetime, timezone

MODES = {"valid", "bad_joint_citation", "bad_report_citation", "http_error"}


def citation(source, field):
    return {key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")} | {
        "field_path": field, "value": source["data"][field]}


def response_for(request, fixture, mode="valid"):
    """Pure protocol assertion and response generation; consumes only received context."""
    if not isinstance(request, dict) or request.get("model") != "gpt-4o":
        raise ValueError("unexpected model protocol")
    messages = request.get("messages")
    if not isinstance(messages, list): raise ValueError("messages missing")
    users = [row.get("content") for row in messages if isinstance(row, dict) and row.get("role") == "user"]
    if len(users) != 1: raise ValueError("one user message required")
    user = users[0]
    if isinstance(user, list):
        prompt = next(part["text"] for part in user if part.get("type") == "text" and part.get("text", "").startswith("{"))
        context = json.loads(prompt)
        if context["scope"]["project_id"] != fixture["project"]["id"] or context["scope"]["daily_log_id"] != fixture["daily_log"]["id"]:
            raise ValueError("unowned joint context")
        inputs = [s for s in context["sources"] if s["source_kind"] == "image_input"]
        expected = {image["id"]: image["sha256"] for image in fixture["images"]}
        if {s["source_id"]: s["data"]["byte_sha256"] for s in inputs} != expected:
            raise ValueError("unexpected image scope")
        actual, pending_id = {}, None
        for part in user:
            if part.get("type") == "text" and part.get("text", "").startswith("image_id="):
                pending_id = part["text"].split("=", 1)[1]
            if part.get("type") == "image_url":
                encoded = part["image_url"]["url"]
                if pending_id is None or not encoded.startswith("data:image/png;base64,"):
                    raise ValueError("expected named native PNG in actual multimodal request")
                raw = base64.b64decode(encoded.split(",", 1)[1], validate=True)
                if not raw.startswith(b"\x89PNG\r\n\x1a\n") or pending_id in actual:
                    raise ValueError("invalid or duplicate image")
                actual[pending_id] = hashlib.sha256(raw).hexdigest(); pending_id = None
        if actual != expected: raise ValueError("actual transmitted image bytes differ")
        log = next(s for s in context["sources"] if s["source_kind"] == "daily_log" and s["source_id"] == fixture["daily_log"]["id"])
        refs = [citation(source, "byte_sha256") for source in inputs] + [citation(log, "completion")]
        if mode == "bad_joint_citation": refs[0]["content_sha256"] = "0" * 64
        output = {"findings": [{"title": "合成原件与申报范围待核", "detail": "本次只定位已发送的合成原件与保存声明，未推断施工事实。",
            "severity": "info", "evidence_basis": "mixed", "citations": refs,
            "suggestion": {"field": "next_day_plan", "text": "请核对本次申报范围与原件，补充现场复核记录。"}}]}
        return "joint_images", output, {"image_count": len(actual), "image_sha256": actual,
                                        "source_count": len(context["sources"])}
    if not isinstance(user, str) or "===== 冻结上下文 =====" not in user:
        raise ValueError("unrecognized report protocol")
    context = json.loads(user.split("===== 冻结上下文 =====", 1)[1].strip())
    if context["project_id"] != fixture["project"]["id"] or context["report_id"] != fixture["weekly_report"]["id"]:
        raise ValueError("unowned report context")
    measurements = [m for m in context["measurements"] if m["period"] == "period" and
                    m["role"] in {"approved_net_quantity", "priced_amount", "entries_without_price"}]
    if {m["currency"] for m in measurements if m["role"] == "priced_amount"} != {"USD", "NGN"}:
        raise ValueError("multi-currency input expectation failed")
    if not any(m["role"] == "entries_without_price" and m["value"] == "1" for m in measurements):
        raise ValueError("unknown price input expectation failed")
    fact = next(f for f in context["facts"] if f["field"].endswith("process_name"))
    claims = [{"section": "summary", "kind": "fact", "text": "", "fact_ids": [],
               "measurement_ids": [m["measurement_id"]]} for m in measurements]
    claims.append({"section": "next_plan", "kind": "proposal", "text": "建议核对合成排水施工的范围与缺价依据。",
                   "fact_ids": [fact["fact_id"]], "measurement_ids": []})
    if mode == "bad_report_citation": claims[-1]["fact_ids"] = ["work_task:unowned#process_name"]
    return "report_narrative", {"claims": claims}, {"measurement_count": len(measurements),
        "currencies": ["NGN", "USD"], "context_sha256": context["context_sha256"]}


def serve(fixture_path, port):
    # No app import, dotenv, database connection, outbound HTTP or business file read.
    spec = importlib.util.spec_from_file_location("r07_path_guard", Path(__file__).with_name("c04_integrated_fixture.py"))
    guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
    if os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1": raise ValueError("synthetic opt-in required")
    root = guard.plain_path(os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT"))
    if root.parent != Path(__file__).resolve().parent or not re.fullmatch(r"mainline-pg-\d{8}T\d{6}Z-[a-f0-9]{12}", root.name):
        raise ValueError("owned runtime required")
    path = guard.plain_path(str(Path(fixture_path).absolute()))
    if path != root / "r07-fixture.json": raise ValueError("only owned R07 fixture allowed")
    fixture = json.loads(path.read_text(encoding="utf-8"))
    if fixture.get("schema_version") != "r07_joint_report_fixture_v1" or fixture.get("synthetic") is not True or fixture.get("owned") is not True:
        raise ValueError("synthetic fixture identity invalid")
    if guard.plain_path(fixture["owned_root"]) != root: raise ValueError("fixture root mismatch")
    if port != int(os.environ.get("ZHIMOU_R07_PROVIDER_PORT", "0")) or port != fixture["provider"]["port"]:
        raise ValueError("receiver port differs from explicit owned configuration")
    key = "r07-synthetic-only-key-" + str(port)
    if fixture["provider"]["key"] != key: raise ValueError("synthetic receiver key mismatch")
    mode = os.environ.get("R07_PROVIDER_MODE", "valid")
    if mode not in MODES: raise ValueError("invalid controlled mode")
    state, lock = {"mode": mode, "requests": 0, "events": []}, threading.Lock()
    receipts = root / "r07-provider-receipts.jsonl"
    def receipt(record):
        with lock, receipts.open("a", encoding="utf-8") as file:
            event = record | {"at": datetime.now(timezone.utc).isoformat(), "synthetic": True}
            file.write(json.dumps(event, ensure_ascii=False) + "\n")
            state["events"].append(event)
            summary = {"synthetic": True, "real_model_verified": False, "mode": state["mode"],
                       "requests": state["requests"], "events": state["events"]}
            temporary = root / "provider-result.pending.json"
            temporary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(root / "provider-result.json")
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def reply(self, status, body):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def do_GET(self):
            if self.path == "/__health": return self.reply(200, {"synthetic": True, "provider": "controlled_protocol"})
            return self.reply(404, {"error": "unknown path"})
        def do_POST(self):
            if self.client_address[0] != "127.0.0.1" or self.headers.get("Authorization") != "Bearer " + key:
                return self.reply(403, {"error": "synthetic receiver authorization required"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4000000: raise ValueError("bounded request required")
                raw = self.rfile.read(size); data = json.loads(raw)
                if self.path == "/__control":
                    if set(data) != {"mode"} or data["mode"] not in MODES: raise ValueError("invalid mode")
                    with lock: state["mode"] = data["mode"]
                    receipt({"event": "control", "mode": data["mode"]})
                    return self.reply(200, {"mode": data["mode"], "synthetic": True})
                if self.path != "/v1/chat/completions": return self.reply(404, {"error": "unknown path"})
                with lock:
                    current_mode = state["mode"]; state["requests"] += 1; number = state["requests"]
                kind, output, meta = response_for(data, fixture, current_mode)
                receipt({"event": "completion", "number": number, "mode": current_mode, "kind": kind,
                         "request_sha256": hashlib.sha256(raw).hexdigest(), **meta})
                if current_mode == "http_error": return self.reply(503, {"error": "controlled synthetic failure"})
                return self.reply(200, {"id": "synthetic-r07-" + str(number), "object": "chat.completion",
                    "model": "gpt-4o", "choices": [{"index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(output, ensure_ascii=False)}}]})
            except Exception as error:
                receipt({"event": "protocol_rejected", "error_type": type(error).__name__})
                return self.reply(422, {"error": "synthetic protocol input rejected"})
    if not 1024 <= port <= 65535 or port in {8001, 3000}: raise ValueError("explicit independent port required")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    with (root / "provider-ready.json").open("x", encoding="utf-8") as file:
        json.dump({"synthetic": True, "pid": os.getpid(), "host": "127.0.0.1", "port": port,
                   "fixture_schema": fixture["schema_version"]}, file)
    receipt({"event": "ready", "port": port})
    try: server.serve_forever()
    finally: server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=os.environ.get("ZHIMOU_R07_FIXTURE"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ZHIMOU_R07_PROVIDER_PORT", "0")))
    args = parser.parse_args()
    try: serve(args.fixture, args.port)
    except Exception as error:
        print("R07 receiver refused/failed: " + type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
