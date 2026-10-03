"""Pure, opt-in project webhook transport; configuration and clients are injected.

This module neither reads application settings nor starts a dispatcher. A receipt
means that the configured gateway accepted the notice, never that a person read
it. The gateway must deduplicate the stable Idempotency-Key on repeated attempts.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping
from urllib.parse import urlsplit
from uuid import UUID

import httpx


MAX_REQUEST_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 4 * 1024
PUBLIC_DELIVERY_ERROR = "项目通知网关投递未确认"
_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z", re.ASCII)
_RECEIPT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}\Z", re.ASCII)
_TEXT_FIELDS = frozenset({
    "title", "action", "rule_code", "severity", "subject_type", "subject_id",
    "subject_label", "plan_version", "as_of", "fact_cutoff", "due_date",
})
_NOTICE_FIELDS = _TEXT_FIELDS | {"evidence_sufficient", "warning_version"}


class PublicDeliveryError(RuntimeError):
    """Safe for persistent error summaries; never carries transport exceptions."""

    def __init__(self) -> None:
        super().__init__(PUBLIC_DELIVERY_ERROR)


@dataclass(frozen=True)
class WebhookTarget:
    project_id: str
    recipient_ref: str
    url: str = field(repr=False)
    secret: str = field(repr=False)


@dataclass(frozen=True)
class TargetRegistry:
    enabled: bool = False
    invalid: bool = False
    _targets: Mapping[tuple[str, str], WebhookTarget] = field(
        default_factory=lambda: MappingProxyType({}), repr=False,
    )

    def targets_for(self, project_id: Any) -> tuple[WebhookTarget, ...]:
        if not self.enabled or self.invalid:
            return ()
        try:
            project = _uuid_text(project_id)
        except ValueError:
            return ()
        return tuple(target for (pid, _), target in self._targets.items() if pid == project)

    def lookup(self, project_id: Any, recipient_ref: Any) -> WebhookTarget | None:
        if not self.enabled or self.invalid or not _valid_alias(recipient_ref):
            return None
        try:
            project = _uuid_text(project_id)
        except ValueError:
            return None
        return self._targets.get((project, recipient_ref))

    def public_status(self, project_id: Any) -> dict:
        count = len(self.targets_for(project_id))
        state = (
            "invalid" if self.invalid else "disabled" if not self.enabled
            else "configured" if count else "not_configured"
        )
        return {"channel": "webhook", "label": "项目通知网关",
                "state": state, "target_count": count}


@dataclass(frozen=True)
class PreparedWebhookRequest:
    url: str = field(repr=False)
    body: bytes = field(repr=False)
    headers: Mapping[str, str] = field(repr=False)
    idempotency_key: str


def _uuid_text(value: Any) -> str:
    if not isinstance(value, (str, UUID)):
        raise ValueError("invalid UUID")
    return str(UUID(str(value)))


def _valid_alias(value: Any) -> bool:
    return isinstance(value, str) and _ALIAS.fullmatch(value) is not None


def _strict_object(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("non-finite JSON number")


def _load_json(raw: str | bytes) -> Any:
    return json.loads(raw, object_pairs_hook=_strict_object, parse_constant=_reject_constant)


def _valid_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return False
    if "\\" in value or "?" in value or "#" in value:
        return False
    try:
        parts = urlsplit(value)
        if (parts.scheme != "https" or not parts.netloc or not parts.hostname
                or parts.username is not None or parts.password is not None):
            return False
        if parts.port is not None and not 1 <= parts.port <= 65535:
            return False
        # Reject addresses httpx would repair or reinterpret after validation.
        parsed = httpx.URL(value)
        return parsed.scheme == "https" and bool(parsed.host) and not parsed.userinfo
    except (ValueError, httpx.InvalidURL):
        return False


def parse_targets(raw_json: str, enabled: bool = False) -> TargetRegistry:
    """Invalid configuration disables the whole registry without exposing inputs."""
    try:
        if not isinstance(raw_json, str) or type(enabled) is not bool:
            raise ValueError("invalid configuration")
        values = _load_json(raw_json) if raw_json.strip() else []
        if not isinstance(values, list):
            raise ValueError("invalid configuration")
        targets = {}
        for value in values:
            if not isinstance(value, dict) or set(value) != {"project_id", "recipient_ref", "url", "secret"}:
                raise ValueError("invalid target")
            project = _uuid_text(value["project_id"])
            alias, url, secret = value["recipient_ref"], value["url"], value["secret"]
            if (not _valid_alias(alias) or not _valid_url(url)
                    or not isinstance(secret, str) or len(secret) < 24):
                raise ValueError("invalid target")
            key = (project, alias)
            if key in targets:
                raise ValueError("duplicate target")
            targets[key] = WebhookTarget(project, alias, url, secret)
        return TargetRegistry(enabled=enabled, _targets=MappingProxyType(targets))
    except Exception:
        return TargetRegistry(enabled=False, invalid=True)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _notice(payload: Any) -> dict:
    if not isinstance(payload, str):
        raise ValueError("invalid payload")
    value = _load_json(payload)
    if not isinstance(value, dict):
        raise ValueError("invalid payload")
    notice = {}
    for name in _NOTICE_FIELDS & value.keys():
        item = value[name]
        if name in _TEXT_FIELDS:
            if item is not None and not isinstance(item, str):
                raise ValueError("invalid notice field")
        elif name == "evidence_sufficient":
            if item is not None and type(item) is not bool:
                raise ValueError("invalid notice field")
        elif item is not None and (type(item) is not int or item < 1):
            raise ValueError("invalid notice field")
        notice[name] = item  # False, explicit null, and omitted values stay distinct.
    return notice


def prepare_request(delivery: Any, registry: TargetRegistry, *, timestamp: int | None = None) -> PreparedWebhookRequest:
    """Expose exact signed bytes for an independent synthetic receiver to verify."""
    try:
        if delivery.channel != "webhook":
            raise ValueError("invalid channel")
        project = _uuid_text(delivery.project_id)
        warning = _uuid_text(delivery.warning_id)
        delivery_id = _uuid_text(delivery.id)
        target = registry.lookup(project, delivery.recipient_ref)
        if target is None:
            raise ValueError("unknown target")
        event = delivery.event_key
        if (not isinstance(event, str) or not event or len(event) > 200
                or any(ord(c) < 32 or ord(c) == 127 for c in event)):
            raise ValueError("invalid event")
        envelope = {"schema_version": 1, "delivery_id": delivery_id, "project_id": project,
                    "warning_id": warning, "event_key": event, "notice": _notice(delivery.payload)}
        body = _canonical_json(envelope)
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        key = hashlib.sha256(_canonical_json([project, event, "webhook", target.recipient_ref])).hexdigest()
        stamp = int(time.time()) if timestamp is None else timestamp
        if type(stamp) is not int or stamp < 0:
            raise ValueError("invalid timestamp")
        signature = hmac.new(target.secret.encode("utf-8"), str(stamp).encode("ascii") + b"." + body,
                             hashlib.sha256).hexdigest()
        headers = MappingProxyType({"Content-Type": "application/json", "Accept-Encoding": "identity",
                                    "Idempotency-Key": key, "X-Zhimou-Timestamp": str(stamp),
                                    "X-Zhimou-Signature": signature})
        return PreparedWebhookRequest(target.url, body, headers, key)
    except Exception:
        pass
    raise PublicDeliveryError()


async def _send(client: httpx.AsyncClient, prepared: PreparedWebhookRequest) -> str:
    async with client.stream("POST", prepared.url, content=prepared.body, headers=dict(prepared.headers),
                             timeout=5.0, follow_redirects=False) as response:
        if response.status_code != 200 or response.headers.get("content-encoding", "identity").lower() != "identity":
            raise PublicDeliveryError()
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                raise PublicDeliveryError()
            data.extend(chunk)
        value = _load_json(bytes(data).decode("utf-8"))
        if (not isinstance(value, dict) or value.get("accepted") is not True
                or value.get("idempotency_key") != prepared.idempotency_key):
            raise PublicDeliveryError()
        receipt = value.get("receipt")
        if not isinstance(receipt, str) or _RECEIPT.fullmatch(receipt) is None:
            raise PublicDeliveryError()
        return "webhook:" + receipt


async def deliver_webhook(delivery: Any, registry: TargetRegistry, client: httpx.AsyncClient | None = None) -> str:
    """Deliver only to the immutable configured HTTPS target, with bounded I/O."""
    try:
        prepared = prepare_request(delivery, registry)
        if client is not None:
            return await _send(client, prepared)
        async with httpx.AsyncClient(timeout=5.0, trust_env=False, follow_redirects=False, verify=True) as owned:
            return await _send(owned, prepared)
    except Exception:
        pass
    # Raise outside the exception handler: raw transport errors are not chained.
    raise PublicDeliveryError()
