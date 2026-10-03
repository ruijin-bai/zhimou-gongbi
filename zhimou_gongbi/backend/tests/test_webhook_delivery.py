"""Synthetic transport contracts only: MockTransport, no settings, DB or sockets."""
import asyncio
import hashlib
import hmac
import json
import traceback
from dataclasses import FrozenInstanceError
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest

from app.services import webhook_delivery as transport


PROJECT_A = "10000000-0000-4000-8000-000000000001"
PROJECT_B = "10000000-0000-4000-8000-000000000002"
WARNING = "20000000-0000-4000-8000-000000000001"
DELIVERY = "30000000-0000-4000-8000-000000000001"
SECRET = "synthetic-secret-only-0123456789"
URL = "https://synthetic-receiver.test/notices"
ALIAS = "site-gateway"
STAMP = 1790899200


def target(**changes):
    value = {"project_id": PROJECT_A, "recipient_ref": ALIAS, "url": URL, "secret": SECRET}
    value.update(changes)
    return value


def registry(*values, enabled=True):
    return transport.parse_targets(json.dumps(list(values) if values else [target()]), enabled)


def delivery(**changes):
    value = {"id": DELIVERY, "project_id": PROJECT_A, "warning_id": WARNING,
             "event_key": f"{WARNING}:create:1", "channel": "webhook", "recipient_ref": ALIAS,
             "payload": json.dumps({"title": "关键节点待核", "action": "create", "rule_code": "critical_node",
                                    "warning_version": 1, "evidence_sufficient": False}, ensure_ascii=False)}
    value.update(changes)
    return SimpleNamespace(**value)


def accepted(request, receipt="synthetic-ack-1"):
    return httpx.Response(200, json={"accepted": True, "idempotency_key": request.headers["Idempotency-Key"],
                                    "receipt": receipt})


def run_mock(handler, item=None, targets=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False) as client:
            result = await transport.deliver_webhook(item or delivery(), targets or registry(), client)
            assert not client.is_closed  # The injected client remains owned by its caller.
            return result
    return asyncio.run(run())


def assert_public_error(call):
    with pytest.raises(transport.PublicDeliveryError) as caught:
        call()
    assert str(caught.value) == transport.PUBLIC_DELIVERY_ERROR
    rendered = "".join(traceback.format_exception(caught.type, caught.value, caught.tb))
    assert SECRET not in rendered
    assert URL not in rendered
    assert caught.value.__context__ is None
    return caught.value


def test_disabled_by_default_and_empty_enabled_registry():
    disabled = transport.parse_targets(json.dumps([target()]))
    assert disabled.targets_for(PROJECT_A) == ()
    assert disabled.lookup(PROJECT_A, ALIAS) is None
    assert disabled.public_status(PROJECT_A) == {
        "channel": "webhook", "label": "项目通知网关", "state": "disabled", "target_count": 0}
    assert transport.parse_targets("", True).public_status(PROJECT_A)["state"] == "not_configured"
    assert transport.parse_targets("[]", True).public_status(PROJECT_A)["target_count"] == 0


def test_project_and_alias_binding_and_public_status():
    targets = registry(target(), target(project_id=PROJECT_B, url="https://second-receiver.test/notices"))
    assert len(targets.targets_for(UUID(PROJECT_A))) == 1
    assert targets.lookup(PROJECT_A, ALIAS).url == URL
    assert targets.lookup(PROJECT_B, ALIAS).url == "https://second-receiver.test/notices"
    assert targets.lookup(PROJECT_A, "another-alias") is None
    assert targets.targets_for("invalid-project") == ()
    assert targets.public_status("40000000-0000-4000-8000-000000000001")["state"] == "not_configured"
    status = targets.public_status(PROJECT_A)
    assert status == {"channel": "webhook", "label": "项目通知网关", "state": "configured", "target_count": 1}
    for text in (repr(targets), repr(targets.lookup(PROJECT_A, ALIAS)), json.dumps(status)):
        assert SECRET not in text and URL not in text
    assert ALIAS not in json.dumps(status)
    with pytest.raises(TypeError):
        targets._targets[(PROJECT_A, ALIAS)] = targets.lookup(PROJECT_B, ALIAS)
    with pytest.raises(FrozenInstanceError):
        targets.lookup(PROJECT_A, ALIAS).url = "http://another.test"


@pytest.mark.parametrize("changes", [
    {"project_id": "not-a-project"}, {"project_id": 1},
    {"recipient_ref": ""}, {"recipient_ref": "a" * 81}, {"recipient_ref": "名字"},
    {"recipient_ref": "somebody@example.test"}, {"recipient_ref": "alias\r\nheader"},
    {"url": "http://synthetic-receiver.test"}, {"url": "/relative"},
    {"url": "https:///missing-host"}, {"url": "https://user:password@synthetic-receiver.test"},
    {"url": "https://synthetic-receiver.test/?secret=synthetic"},
    {"url": "https://synthetic-receiver.test?"}, {"url": "https://synthetic-receiver.test#"},
    {"url": "https://synthetic-receiver.test\n/notices"},
    {"url": "https://synthetic-receiver.test\\other.test/notices"},
    {"url": "https://synthetic-receiver.test:bad/notices"},
    {"url": "https://synthetic-receiver.test:0/notices"},
    {"secret": "short"}, {"secret": None}, {"extra": "unrecognized"},
])
def test_invalid_target_disables_whole_registry(changes):
    targets = registry(target(project_id=PROJECT_B), target(**changes))
    assert targets.invalid and not targets.enabled
    assert targets.targets_for(PROJECT_A) == targets.targets_for(PROJECT_B) == ()
    assert targets.public_status(PROJECT_A)["state"] == "invalid"
    assert SECRET not in repr(targets) and URL not in repr(targets)


@pytest.mark.parametrize("raw,enabled", [
    ("{", True), ("{}", True), ("null", True), ("[null]", True),
    ('[{"project_id":"one","project_id":"two"}]', True),
    ("[NaN]", True), (None, True), ("[]", "true"),
])
def test_invalid_json_or_switch_is_safe_invalid_registry(raw, enabled):
    targets = transport.parse_targets(raw, enabled)
    assert targets.public_status(PROJECT_A) == {
        "channel": "webhook", "label": "项目通知网关", "state": "invalid", "target_count": 0}


def test_duplicate_project_alias_fails_closed_but_other_project_is_legal():
    assert registry(target(), target(url="https://different.test")).invalid
    assert not registry(target(), target(project_id=PROJECT_B)).invalid


@pytest.mark.parametrize("changes", [
    {"project_id": PROJECT_B}, {"recipient_ref": "unknown"}, {"channel": "in_app"},
    {"project_id": "bad"}, {"warning_id": None}, {"warning_id": "bad"}, {"id": "bad"},
    {"event_key": ""}, {"event_key": "a" * 201}, {"event_key": "bad\nkey"},
])
def test_unknown_or_invalid_delivery_never_sends(changes):
    seen = []
    def handler(request):
        seen.append(request)
        return accepted(request)
    assert_public_error(lambda: run_mock(handler, delivery(**changes)))
    assert seen == []


@pytest.mark.parametrize("targets", [
    transport.parse_targets(json.dumps([target()])),
    transport.parse_targets("broken", True),
    transport.parse_targets("[]", True),
])
def test_disabled_invalid_and_unconfigured_never_create_a_client(monkeypatch, targets):
    calls = []
    def forbidden_client(**kwargs):
        calls.append(kwargs)
        raise AssertionError("must not create a client")
    monkeypatch.setattr(transport.httpx, "AsyncClient", forbidden_client)
    assert_public_error(lambda: asyncio.run(transport.deliver_webhook(delivery(), targets)))
    assert calls == []


def test_canonical_envelope_whitelist_signature_and_stable_idempotency():
    payload = {"title": "关键节点待核", "evidence_sufficient": False, "warning_version": None,
               "plan_version": "unknown", "due_date": None, "secret": SECRET,
               "url": URL, "image": "raw-image", "body": "private-daily-log", "extra": {"password": SECRET}}
    item = delivery(payload=json.dumps(payload, ensure_ascii=False))
    prepared = transport.prepare_request(item, registry(), timestamp=STAMP)
    value = json.loads(prepared.body)
    assert value == {"schema_version": 1, "delivery_id": DELIVERY, "project_id": PROJECT_A,
                     "warning_id": WARNING, "event_key": f"{WARNING}:create:1",
                     "notice": {"title": "关键节点待核", "evidence_sufficient": False,
                                "warning_version": None, "plan_version": "unknown", "due_date": None}}
    assert SECRET.encode() not in prepared.body and URL.encode() not in prepared.body
    assert b"raw-image" not in prepared.body and b"private-daily-log" not in prepared.body
    key_input = f'["{PROJECT_A}","{WARNING}:create:1","webhook","{ALIAS}"]'.encode()
    assert prepared.idempotency_key == hashlib.sha256(key_input).hexdigest()
    assert prepared.headers["Idempotency-Key"] == prepared.idempotency_key
    expected = hmac.new(SECRET.encode(), str(STAMP).encode() + b"." + prepared.body, hashlib.sha256).hexdigest()
    assert prepared.headers["X-Zhimou-Signature"] == expected
    assert prepared.headers["X-Zhimou-Timestamp"] == str(STAMP)
    assert SECRET not in repr(prepared)
    reversed_item = delivery(payload=json.dumps(dict(reversed(list(payload.items()))), ensure_ascii=False))
    retry = transport.prepare_request(reversed_item, registry(), timestamp=STAMP)
    assert retry.body == prepared.body and retry.headers == prepared.headers
    later = transport.prepare_request(item, registry(), timestamp=STAMP + 60)
    assert later.idempotency_key == prepared.idempotency_key and later.body == prepared.body
    assert later.headers["X-Zhimou-Signature"] != prepared.headers["X-Zhimou-Signature"]
    with pytest.raises(TypeError):
        prepared.headers["Idempotency-Key"] = "altered"


def test_idempotency_changes_with_project_event_or_recipient_but_not_retry_delivery_id():
    targets = registry(target(), target(project_id=PROJECT_B), target(recipient_ref="second-gateway"))
    base = transport.prepare_request(delivery(), targets, timestamp=STAMP).idempotency_key
    for changes in ({"project_id": PROJECT_B}, {"event_key": "another-event"}, {"recipient_ref": "second-gateway"}):
        assert transport.prepare_request(delivery(**changes), targets, timestamp=STAMP).idempotency_key != base
    another_id = "30000000-0000-4000-8000-000000000002"
    assert transport.prepare_request(delivery(id=another_id), targets, timestamp=STAMP).idempotency_key == base


@pytest.mark.parametrize("evidence", [True, False, None])
def test_true_false_and_unknown_evidence_are_not_coerced(evidence):
    item = delivery(payload=json.dumps({"evidence_sufficient": evidence}))
    assert json.loads(transport.prepare_request(item, registry()).body)["notice"]["evidence_sufficient"] is evidence
    missing = delivery(payload="{}")
    assert "evidence_sufficient" not in json.loads(transport.prepare_request(missing, registry()).body)["notice"]


@pytest.mark.parametrize("payload", [
    "[]", "null", "not-json", '{"title":"a","title":"b"}', '{"title":NaN}',
    '{"title":{"text":"body"}}', '{"action":false}', '{"evidence_sufficient":0}',
    '{"evidence_sufficient":"unknown"}', '{"warning_version":false}',
    '{"warning_version":0}', '{"warning_version":"unknown"}', '{"warning_version":1.5}',
    {"title": "not JSON text"},
])
def test_invalid_payload_or_notice_types_are_rejected_before_network(payload):
    seen = []
    def handler(request):
        seen.append(request)
        return accepted(request)
    assert_public_error(lambda: run_mock(handler, delivery(payload=payload)))
    assert seen == []


def test_request_limit_is_utf8_bytes_not_character_count():
    seen = []
    def handler(request):
        seen.append(request)
        return accepted(request)
    item = delivery(payload=json.dumps({"title": "中" * 6000}, ensure_ascii=False))
    assert_public_error(lambda: run_mock(handler, item))
    assert seen == []
    assert len(transport.prepare_request(delivery(payload=json.dumps({"title": "中" * 1000}, ensure_ascii=False)), registry()).body) < 16 * 1024


def test_success_is_signed_exact_target_and_explicit_receipt(monkeypatch):
    monkeypatch.setattr(transport.time, "time", lambda: STAMP)
    seen = []
    def handler(request):
        seen.append(request)
        assert str(request.url) == URL and request.method == "POST"
        assert request.headers["X-Zhimou-Timestamp"] == str(STAMP)
        signed = hmac.new(SECRET.encode(), str(STAMP).encode() + b"." + request.content, hashlib.sha256).hexdigest()
        assert hmac.compare_digest(request.headers["X-Zhimou-Signature"], signed)
        assert request.extensions["timeout"] == {"connect": 5.0, "read": 5.0, "write": 5.0, "pool": 5.0}
        return accepted(request)
    assert run_mock(handler) == "webhook:synthetic-ack-1"
    assert len(seen) == 1


def test_acceptance_lost_then_retry_uses_same_key_and_one_receiver_effect(monkeypatch):
    receipts, attempts, bodies = {}, [], []
    monkeypatch.setattr(transport.time, "time", lambda: STAMP)
    def receiver(request):
        key = request.headers["Idempotency-Key"]
        attempts.append(key)
        bodies.append(request.content)
        if key not in receipts:
            receipts[key] = "synthetic-once-1"
            # The gateway accepted, but its reply was lost. Retry must retain key.
            raise httpx.ReadTimeout("synthetic acknowledgement lost")
        return accepted(request, receipts[key])
    assert_public_error(lambda: run_mock(receiver))
    monkeypatch.setattr(transport.time, "time", lambda: STAMP + 60)
    assert run_mock(receiver) == "webhook:synthetic-once-1"
    assert len(receipts) == 1 and attempts[0] == attempts[1] and bodies[0] == bodies[1]


@pytest.mark.parametrize("receipt", ["", "a" * 121, "bad\nheader", "bad\rheader", "名字", "https://bad.test", "receipt with spaces", 1, None])
def test_malicious_or_invalid_receipts_do_not_count_as_success(receipt):
    assert_public_error(lambda: run_mock(lambda request: accepted(request, receipt)))


@pytest.mark.parametrize("reply", [
    {}, {"accepted": False}, {"accepted": 1}, {"accepted": "true"},
    {"accepted": True, "idempotency_key": "wrong", "receipt": "ack"},
    {"accepted": True, "receipt": "ack"}, [], None,
])
def test_http_200_without_matching_acceptance_is_not_delivered(reply):
    assert_public_error(lambda: run_mock(lambda request: httpx.Response(200, json=reply)))


@pytest.mark.parametrize("status", [201, 202, 204, 301, 302, 307, 308, 400, 429, 500, 503])
def test_non_200_and_redirect_never_delivered_or_followed(status):
    seen = []
    def handler(request):
        seen.append(str(request.url))
        response = accepted(request)
        response.status_code = status
        response.headers["Location"] = "https://must-not-be-followed.test"
        return response
    assert_public_error(lambda: run_mock(handler))
    assert seen == [URL]


@pytest.mark.parametrize("content,headers", [
    (b"not-json", {}), (b"\xff", {}), (b" " * 4097, {}),
    (b'{"accepted":true,"accepted":false}', {}),
    (b"{}", {"Content-Encoding": "gzip"}),
])
def test_malformed_or_oversized_response_is_constant_error(content, headers):
    assert_public_error(lambda: run_mock(lambda request: httpx.Response(200, content=content, headers=headers)))


def test_stream_limit_is_enforced_across_chunks():
    class SyntheticStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b" " * 3000
            yield b" " * 1097
    assert_public_error(lambda: run_mock(lambda request: httpx.Response(200, stream=SyntheticStream())))


def test_response_limit_includes_exact_4096_byte_valid_reply():
    def receiver(request):
        content = json.dumps({"accepted": True, "idempotency_key": request.headers["Idempotency-Key"],
                              "receipt": "boundary-ack"}).encode()
        return httpx.Response(200, content=content + b" " * (4096 - len(content)))
    assert run_mock(receiver) == "webhook:boundary-ack"


@pytest.mark.parametrize("exception", [httpx.ReadTimeout, httpx.ConnectError, RuntimeError])
def test_raw_transport_exception_secrets_are_not_chained_or_returned(exception):
    def handler(_request):
        raise exception(f"secret={SECRET} url={URL}")
    error = assert_public_error(lambda: run_mock(handler))
    assert SECRET not in repr(error) and URL not in repr(error)


def test_owned_production_client_has_fixed_safety_options(monkeypatch):
    original_client = httpx.AsyncClient
    calls = []
    seen = []
    def handler(request):
        seen.append(request)
        return accepted(request)
    def mock_owned_client(**kwargs):
        calls.append(kwargs)
        return original_client(**kwargs, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(transport.httpx, "AsyncClient", mock_owned_client)
    assert asyncio.run(transport.deliver_webhook(delivery(), registry())) == "webhook:synthetic-ack-1"
    assert calls == [{"timeout": 5.0, "trust_env": False, "follow_redirects": False, "verify": True}]
    assert len(seen) == 1
