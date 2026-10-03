"""Image idempotency key: same key + same content = replay; same key + different content = conflict.

服务端权威侧（R11）：幂等键与项目/分项/内容摘要绑定；同键不同载荷必须冲突，
不能把新上传的现场影像静默丢弃、只回一条旧记录。
"""
import io
import hashlib
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login

BASE = "/api/v1"

# 1x1 PNG（含正确魔数，能过文件签名校验）
PNG_ONE = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c6360000002000100ffff03000006000557bfabd400"
    "00000049454e44ae426082"
)
# 另一张 1x1 PNG：颜色不同 → 字节不同
PNG_TWO = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c6360f8cf00000301010018dd8db00000000049454e"
    "44ae426082"
)


@pytest.fixture(scope="module")
def scenario():
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project = create_project(client, admin, f"T05-{uuid.uuid4().hex[:8]}")
        workpoint = create_workpoint(client, admin, {
            "project_id": project,
            "name": "T05 幂等分项",
            "code": f"T05-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
        yield client, auth_header(admin), project, workpoint["id"], admin


def _upload(client, headers, project_id, workpoint_id, key, content: bytes, filename="field.png"):
    return client.post(
        f"{BASE}/images/upload",
        headers=headers,
        data={
            "project_id": project_id,
            "workpoint_id": workpoint_id,
            "capture_method": "phone",
            "idempotency_key": key,
        },
        files={"files": (filename, io.BytesIO(content), "image/png")},
    )


def test_same_key_same_content_is_replay_without_duplicate(scenario):
    client, headers, project, workpoint_id, _admin = scenario
    key = f"t05-{uuid.uuid4().hex}"

    first = _upload(client, headers, project, workpoint_id, key, PNG_ONE)
    assert first.status_code == 200, first.text
    created = first.json()["data"]
    assert len(created) == 1
    assert created[0].get("idempotent_replayed") is not True

    # 模拟"服务端已入库但回包丢失"后的重试：同一个键、同一份内容
    replay = _upload(client, headers, project, workpoint_id, key, PNG_ONE)
    assert replay.status_code == 200, replay.text
    replayed = replay.json()["data"]
    assert len(replayed) == 1
    assert replayed[0]["id"] == created[0]["id"], "重试必须回到同一条影像记录"
    assert replayed[0].get("idempotent_replayed") is True


def test_same_key_different_content_conflicts(scenario):
    client, headers, project, workpoint_id, _admin = scenario
    key = f"t05-{uuid.uuid4().hex}"

    first = _upload(client, headers, project, workpoint_id, key, PNG_ONE)
    assert first.status_code == 200, first.text
    created_id = first.json()["data"][0]["id"]

    # 同键不同内容：必须报冲突，而不是回旧记录
    conflict = _upload(client, headers, project, workpoint_id, key, PNG_TWO, filename="other.png")
    assert conflict.status_code == 409, (
        f"expected 409 got {conflict.status_code}; body={conflict.text[:400]}; "
        f"PNG_ONE_SHA={hashlib.sha256(PNG_ONE).hexdigest()[:12]} PNG_TWO_SHA={hashlib.sha256(PNG_TWO).hexdigest()[:12]}"
    )

    # 旧记录仍在，且没有被覆盖
    detail = client.get(f"{BASE}/images/{created_id}", headers=headers)
    assert detail.status_code == 200, detail.text


def test_same_key_other_workpoint_is_rejected(scenario):
    client, headers, project, workpoint_id, admin = scenario
    other = create_workpoint(client, admin, {
        "project_id": project,
        "name": "T05 另一个分项",
        "code": f"T05B-{uuid.uuid4().hex[:8]}",
        "node_type": "subdivision",
    })
    key = f"t05-{uuid.uuid4().hex}"
    assert _upload(client, headers, project, workpoint_id, key, PNG_ONE).status_code == 200

    moved = _upload(client, headers, project, other["id"], key, PNG_ONE)
    assert moved.status_code in (409, 422), moved.text
