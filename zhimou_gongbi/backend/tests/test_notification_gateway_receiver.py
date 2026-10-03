"""Owned HTTPS gateway acceptance through the real default warning sender.

Requires the existing isolated synthetic runner. No application lifespan, seed,
original database/configuration, real contacts, or non-loopback connection is
used. Certificates and keys are newly generated under this test's tmp_path.
"""
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import re
import ssl
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import or_, select


# Refuse application imports outside the explicit owned synthetic runner.
if os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
    pytest.skip("HTTPS gateway acceptance requires the explicit synthetic runner", allow_module_level=True)
pytest.importorskip("cryptography")
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.config import settings
from app.database import async_session_factory
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.warning import OutboxDelivery, OutboxStatus, Warning
from app.services import project_warning_delivery_service as gateway
from app.services import webhook_delivery
from app.services.warning_service import WarningService


STAMP = datetime(2026, 6, 30)
ALIAS = "synthetic-tls-gateway"
SECRET = "synthetic-tls-signing-key-only-not-a-credential"
PRIVATE_EVIDENCE = "synthetic-private-evidence-not-for-the-gateway"
NOTICE_FIELDS = {
    "title", "action", "rule_code", "severity", "subject_type", "subject_id",
    "subject_label", "plan_version", "as_of", "fact_cutoff",
    "evidence_sufficient", "warning_version", "due_date",
}


@pytest.fixture(autouse=True)
def default_off_configuration(monkeypatch):
    # This module owns its fixture; another test module's autouse does not apply.
    monkeypatch.setattr(settings, "OUTBOX_DISPATCH_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_TARGETS_JSON", "[]")


def _issue_certificates(tmp_path):
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic gateway acceptance CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
          .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False,
              key_encipherment=False, data_encipherment=False, key_agreement=False,
              key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic loopback receiver")])
    server_cert = (x509.CertificateBuilder().subject_name(server_name).issuer_name(ca.subject)
          .public_key(server_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(server_key.public_key()), critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
          .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
          .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
              key_encipherment=True, data_encipherment=False, key_agreement=False,
              key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    ca_path = tmp_path / "synthetic-ca.pem"
    cert_path = tmp_path / "synthetic-receiver.pem"
    key_path = tmp_path / "synthetic-receiver-key.pem"
    ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    cert_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(server_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return ca_path, cert_path, key_path


class _ReceiverRejected(ValueError):
    def __init__(self, code):
        self.code = code  # All callers supply a fixed validation code below.
        super().__init__("synthetic receiver validation failed")


class _ReceiverState:
    def __init__(self):
        self.lock = threading.Lock()
        self.expected = None
        self.accepted = {}
        self.requests = []
        self.errors = []

    @staticmethod
    def require(condition, code):
        if not condition:
            raise _ReceiverRejected(code)

    def accept(self, headers, body):
        """Independent receiver verification; no production envelope helper used."""
        expected = self.expected
        self.require(expected is not None, "receiver scope was not initialized")
        timestamp = headers.get("X-Zhimou-Timestamp", "")
        self.require(re.fullmatch(r"[0-9]{1,20}", timestamp) is not None, "invalid timestamp")
        self.require(abs(time.time() - int(timestamp)) <= 60, "timestamp outside synthetic receipt window")
        signature = hmac.new(SECRET.encode("utf-8"), timestamp.encode("ascii") + b"." + body,
                             hashlib.sha256).hexdigest()
        self.require(hmac.compare_digest(headers.get("X-Zhimou-Signature", ""), signature), "invalid signature")
        value = json.loads(body.decode("utf-8"))
        self.require(isinstance(value, dict) and set(value) == {
            "schema_version", "delivery_id", "project_id", "warning_id", "event_key", "notice"}, "invalid envelope fields")
        self.require(type(value["schema_version"]) is int and value["schema_version"] == 1, "invalid schema version")
        for name in ("delivery_id", "project_id", "warning_id", "event_key"):
            self.require(value[name] == expected[name], "incorrect project or event scope")
        notice = value["notice"]
        self.require(isinstance(notice, dict) and set(notice) == NOTICE_FIELDS, "notice fields are not the whitelist")
        self.require(notice == expected["notice"], "notice is not the committed event snapshot")
        self.require(notice["evidence_sufficient"] is True and type(notice["warning_version"]) is int,
                     "evidence or version type changed")
        for private in (SECRET, PRIVATE_EVIDENCE, expected["url"]):
            self.require(private.encode("utf-8") not in body, "private data reached the gateway")
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                               allow_nan=False).encode("utf-8")
        self.require(body == canonical, "request body is not canonical UTF8")
        # Recompute the official sender contract from receiver-owned scope values.
        key_source = json.dumps([expected["project_id"], expected["event_key"], "webhook", ALIAS],
                                sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        expected_key = hashlib.sha256(key_source).hexdigest()
        self.require(headers.get("Idempotency-Key") == expected_key, "incorrect idempotency key")
        with self.lock:
            if expected_key not in self.accepted:
                self.accepted[expected_key] = {"body": body, "receipt": f"synthetic-ack-{expected_key[:16]}"}
            self.require(self.accepted[expected_key]["body"] == body, "idempotent event body changed")
            self.requests.append({"key": expected_key, "body": body, "signature_verified": True,
                                  "scope_verified": True, "tls": True})
            receipt = self.accepted[expected_key]["receipt"]
            # First acceptance has a lost success acknowledgement; retry sees it.
            status = 503 if len(self.requests) == 1 else 200
        return status, {"accepted": True, "idempotency_key": expected_key, "receipt": receipt}


@pytest.fixture
def owned_https_receiver(tmp_path):
    ca_path, cert_path, key_path = _issue_certificates(tmp_path)
    state = _ReceiverState()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, _format, *_args):
            pass  # Never log headers, bodies, or generated signing material.

        def do_POST(self):
            try:
                state.require(self.client_address[0] == "127.0.0.1" and self.path == "/notices", "non-owned endpoint")
                state.require(isinstance(self.connection, ssl.SSLSocket) and self.connection.cipher() is not None,
                              "request did not use TLS")
                length = int(self.headers.get("Content-Length", "0"))
                state.require(0 < length <= 16 * 1024, "invalid request size")
                body = self.rfile.read(length)
                state.require(len(body) == length, "incomplete request body")
                status, payload = state.accept(self.headers, body)
            except Exception as exc:
                with state.lock:
                    # Controlled validation codes only; never include input bytes.
                    state.errors.append(exc.code if isinstance(exc, _ReceiverRejected)
                                        else "receiver_internal_failure")
                status, payload = 400, {"accepted": False, "error": "synthetic receiver rejected request"}
            response = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(response)
            self.close_connection = True

    server = HTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05},
                              name="synthetic-loopback-https-gateway", daemon=True)
    thread.start()
    client_context = ssl.create_default_context(cafile=str(ca_path))
    assert client_context.check_hostname and client_context.verify_mode == ssl.CERT_REQUIRED
    receiver = SimpleNamespace(state=state, url=f"https://127.0.0.1:{server.server_port}/notices",
                               port=server.server_port, client_context=client_context)
    try:
        yield receiver
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive(), "Owned gateway thread failed to stop"


async def _base():
    suffix = uuid.uuid4().hex[:12]
    async with async_session_factory() as db:
        project = Project(name=f"Synthetic TLS gateway {suffix}", code=f"TLS-A-{suffix}",
                          status="active", is_active=True)
        other = Project(name=f"Synthetic other TLS scope {suffix}", code=f"TLS-B-{suffix}",
                        status="active", is_active=True)
        users = [User(username=f"tls-{scope}-{suffix}", full_name=f"Synthetic TLS {scope}",
                      password_hash="synthetic-no-login-credential", role=UserRole.technician, is_active=True)
                 for scope in ("a", "b")]
        assert all(len(user.username) <= 50 for user in users)
        db.add_all([project, other, *users])
        await db.flush()
        db.add_all([UserProjectLink(user_id=users[0].id, project_id=project.id),
                    UserProjectLink(user_id=users[1].id, project_id=other.id)])
        await db.commit()
        return str(project.id), str(other.id), str(users[0].id), str(users[1].id)


async def _scan(db, project_id, owner_id, task_id):
    variance = {"as_of": "2026-06-30", "items": [{
        "task_id": task_id, "task_name": "Synthetic HTTPS critical notice", "task_code": "SYN-TLS-1",
        "planned_finish": "2026-06-29", "actual_percent": 60, "planned_percent": 100,
        "percent_gap": None, "total_float_hours": None, "entry_ids": [PRIVATE_EVIDENCE],
    }]}
    result = await WarningService.scan_from_variance(db, project_id=project_id, variance=variance,
        as_of=STAMP, fact_cutoff=STAMP, plan_version="synthetic-plan-v1", owner_map={task_id: {"id": owner_id}})
    assert len(result["warning_ids"]) == 1
    return await WarningService.get_warning(db, result["warning_ids"][0])


async def _rows(db, project_id):
    return (await db.execute(select(OutboxDelivery).where(OutboxDelivery.project_id == project_id))).scalars().all()


async def _assert_only_due_owned_row(db, row_id, now):
    due_ids = (await db.execute(select(OutboxDelivery.id).where(OutboxDelivery.status == OutboxStatus.pending,
        or_(OutboxDelivery.next_attempt_at.is_(None), OutboxDelivery.next_attempt_at <= now)))).scalars().all()
    assert {str(value) for value in due_ids} == {row_id}, "Historical synthetic dispatch window is not isolated"


def test_default_sender_real_https_receipt_loss_retries_without_duplicate_gateway_effect(monkeypatch, owned_https_receiver):
    receiver = owned_https_receiver
    original_client = httpx.AsyncClient
    client_options, wire_requests, transport_failures = [], [], []

    def safe_transport_failure(error, phase):
        chain, seen = [], set()
        current = error
        while current is not None and id(current) not in seen and len(chain) < 10:
            seen.add(id(current))
            chain.append(current)
            current = current.__cause__ or current.__context__
        if any(isinstance(item, ssl.SSLCertVerificationError) for item in chain):
            category = "tls_certificate"
        elif any(isinstance(item, ssl.SSLError) for item in chain):
            category = "tls"
        elif any(isinstance(item, AssertionError) for item in chain):
            category = "test_assertion"
        elif any(isinstance(item, httpx.TimeoutException) for item in chain):
            category = "timeout"
        elif any(isinstance(item, (httpx.ConnectError, ConnectionError, OSError)) for item in chain):
            category = "connection"
        else:
            category = "transport_other"
        # Never collect str/repr, request objects, headers, URL, or body. Numeric
        # OpenSSL verification codes can explain a strict certificate rejection.
        types = [type(item).__name__ for item in chain]
        verify_codes = [item.verify_code for item in chain
                        if isinstance(item, ssl.SSLCertVerificationError)
                        and type(item.verify_code) is int]
        return {"phase": phase, "category": category, "exception_types": types,
                "tls_verify_codes": verify_codes}

    class DiagnosticClient(original_client):
        async def send(self, request, *args, **kwargs):
            try:
                return await super().send(request, *args, **kwargs)
            except Exception as error:
                transport_failures.append(safe_transport_failure(error, "send"))
                raise

    async def require_owned_request(request):
        assert request.url.scheme == "https" and request.url.host == "127.0.0.1"
        assert request.url.port == receiver.port and request.url.path == "/notices"
        assert not request.url.userinfo and not request.url.query and not request.url.fragment
        wire_requests.append(str(request.url))

    def owned_ca_client(**options):
        assert options == {"timeout": 5.0, "trust_env": False, "follow_redirects": False, "verify": True}
        client_options.append(dict(options))
        # Use the original production class and live socket transport. Only trust
        # is changed to this test's CA; TLS/hostname validation remain required.
        options["verify"] = receiver.client_context
        try:
            client = DiagnosticClient(**options)
        except Exception as error:
            transport_failures.append(safe_transport_failure(error, "construction"))
            raise
        client.event_hooks["request"].append(require_owned_request)
        return client

    monkeypatch.setattr(webhook_delivery.httpx, "AsyncClient", owned_ca_client)

    async def run():
        pid, other, owner, other_owner = await _base()
        assert gateway.configured_registry().public_status(pid)["state"] == "disabled"
        raw = json.dumps([{"project_id": pid, "recipient_ref": ALIAS, "url": receiver.url, "secret": SECRET}])
        monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_ENABLED", True)
        monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_TARGETS_JSON", raw)
        assert gateway.configured_registry().public_status(pid) == {
            "channel": "webhook", "label": "项目通知网关", "state": "configured", "target_count": 1}
        assert gateway.configured_registry().targets_for(other) == ()
        task = f"synthetic-tls-{uuid.uuid4().hex[:12]}"
        async with async_session_factory() as db:
            warning = await _scan(db, pid, owner, task)
            other_warning = await _scan(db, other, other_owner, f"other-{task}")
            assert other_warning.project_id != warning.project_id
            assert len(await _rows(db, other)) == 1
            assert (await _rows(db, other))[0].channel == "in_app"
            rows = await _rows(db, pid)
            assert len(rows) == 2
            inside = next(row for row in rows if row.channel == "in_app")
            external = next(row for row in rows if row.channel == "webhook")
            assert external.status == OutboxStatus.pending and external.attempt == 0
            assert external.receipt is None and external.delivered_at is None
            assert inside.status == OutboxStatus.delivered and inside.read_at is None
            assert str(inside.recipient_ref) == owner and inside.receipt.startswith("in_app:")
            before_business = (warning.version, warning.status, warning.round)
            before_in_app = (inside.status, inside.receipt, inside.delivered_at, inside.read_at)
            wid, row_id, inside_id = str(warning.id), str(external.id), str(inside.id)
            payload_snapshot = external.payload
            receiver.state.expected = {"delivery_id": row_id, "project_id": pid,
                "warning_id": wid, "event_key": external.event_key, "notice": json.loads(external.payload),
                "url": receiver.url}
            assert set(receiver.state.expected["notice"]) == NOTICE_FIELDS
            # Only our owned row moves into the isolated historical dispatch
            # window; all unrelated synthetic rows retain their actual due times.
            external.next_attempt_at = STAMP
            await db.commit()
        assert receiver.state.requests == [], "Creating warnings must never synchronously send"
        assert client_options == []

        async with async_session_factory() as db:
            await _assert_only_due_owned_row(db, row_id, STAMP)
            first = await WarningService.deliver_pending(db, now=STAMP)
            assert first == {"delivered": 0, "failed": 1, "visited": 1}
            await db.commit()
        assert len(client_options) == 1, {"category": "client_construction_count", "count": len(client_options)}
        assert len(wire_requests) == 1 and wire_requests[0] == receiver.url, {
            "category": "owned_request_count_or_scope", "count": len(wire_requests)}
        assert not transport_failures, {"category": "transport_failure", "diagnostics": transport_failures}
        with receiver.state.lock:
            assert not receiver.state.errors, {"category": "receiver_validation", "codes": receiver.state.errors}
        async with async_session_factory() as db:
            external = await db.get(OutboxDelivery, row_id)
            assert external.status == OutboxStatus.pending and external.attempt == 1
            assert external.next_attempt_at == STAMP + timedelta(minutes=1)
            assert external.receipt is None and external.delivered_at is None
            assert external.last_error == webhook_delivery.PUBLIC_DELIVERY_ERROR
            assert SECRET not in external.last_error and receiver.url not in external.last_error
            assert external.payload == payload_snapshot
            first_queue = await gateway.queue_snapshot(db, pid)
            assert first_queue["counts"] == {"pending": 1, "delivered": 1, "failed": 0, "retrying": 1}
            assert len(receiver.state.accepted) == 1 and len(receiver.state.requests) == 1
            due = external.next_attempt_at
            early = await WarningService.deliver_pending(db, now=due - timedelta(microseconds=1))
            assert early == {"delivered": 0, "failed": 0, "visited": 0}
            assert external.attempt == 1 and len(receiver.state.requests) == 1
            await db.commit()

        async with async_session_factory() as db:
            await _assert_only_due_owned_row(db, row_id, due)
            second = await WarningService.deliver_pending(db, now=due)
            assert second == {"delivered": 1, "failed": 0, "visited": 1}
            await db.commit()
        async with async_session_factory() as db:
            external = await db.get(OutboxDelivery, row_id)
            inside = await db.get(OutboxDelivery, inside_id)
            warning = await db.get(Warning, wid)
            assert external.status == OutboxStatus.delivered and external.attempt == 2
            assert external.delivered_at == due and external.next_attempt_at is None and external.last_error is None
            assert external.read_at is None and external.payload == payload_snapshot
            assert (inside.status, inside.receipt, inside.delivered_at, inside.read_at) == before_in_app
            assert (warning.version, warning.status, warning.round) == before_business
            with receiver.state.lock:
                assert receiver.state.errors == []
                assert len(receiver.state.accepted) == 1 and len(receiver.state.requests) == 2
                receipts = list(receiver.state.accepted.values())
                assert external.receipt == "webhook:" + receipts[0]["receipt"]
                assert receiver.state.requests[0]["key"] == receiver.state.requests[1]["key"]
                assert receiver.state.requests[0]["body"] == receiver.state.requests[1]["body"]
                assert all(row["signature_verified"] and row["scope_verified"] and row["tls"]
                           for row in receiver.state.requests)
            queue = await gateway.queue_snapshot(db, pid)
            assert queue["total"] == 2 and queue["pending"] == 0
            assert queue["counts"] == {"pending": 0, "delivered": 2, "failed": 0, "retrying": 0}
            assert SECRET not in json.dumps(queue) and receiver.url not in json.dumps(queue)
            again = await WarningService.deliver_pending(db, now=due + timedelta(seconds=1))
            assert again == {"delivered": 0, "failed": 0, "visited": 0}
            await _scan(db, pid, owner, task)
            assert len(await _rows(db, pid)) == 2  # Same business event does not requeue.
            await db.commit()
        assert len(client_options) == len(wire_requests) == len(receiver.state.requests) == 2
        assert wire_requests == [receiver.url, receiver.url]
    asyncio.run(run())
