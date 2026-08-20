"""手机采集端影像上传契约回归。"""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import images as image_api
from app.main import app

BASE = "/api/v1"


def _login(client: TestClient) -> str:
    response = client.post(
        f"{BASE}/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _jpeg_bytes() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (16, 16), color=(0, 91, 172)).save(output, format="JPEG")
    return output.getvalue()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_mobile_upload_persists_time_remark_and_location(client: TestClient, tmp_path):
    token = _login(client)
    headers = _headers(token)
    image_api.image_service.storage.upload_dir = str(tmp_path)

    project_response = client.post(
        f"{BASE}/projects",
        headers=headers,
        json={"name": "手机采集回归项目", "code": "QA-MOBILE-CAPTURE"},
    )
    assert project_response.status_code == 200, project_response.text
    project_id = project_response.json()["data"]["id"]
    image_id = None
    try:
        workpoint_response = client.post(
            f"{BASE}/workpoints",
            headers=headers,
            json={
                "project_id": project_id,
                "name": "现场采集末级节点",
                "node_type": "inspection_batch",
            },
        )
        assert workpoint_response.status_code == 200, workpoint_response.text
        workpoint_id = workpoint_response.json()["data"]["id"]

        response = client.post(
            f"{BASE}/images/upload",
            headers=headers,
            data={
                "project_id": project_id,
                "workpoint_id": workpoint_id,
                "capture_method": "phone",
                "capture_time": "2026-08-19T10:30:00Z",
                "remark": "墩身钢筋绑扎完成，现场复核合格",
                "latitude": "6.5244",
                "longitude": "3.3792",
                "location_accuracy": "8.5",
            },
            files={"files": ("mobile-capture.jpg", _jpeg_bytes(), "image/jpeg")},
        )
        assert response.status_code == 200, response.text
        uploaded = response.json()["data"][0]
        image_id = uploaded["id"]
        assert uploaded["project_id"] == project_id
        assert uploaded["workpoint_id"] == workpoint_id
        assert uploaded["capture_method"] == "phone"
        assert uploaded["capture_time"].startswith("2026-08-19T10:30:00")
        assert uploaded["remark"] == "墩身钢筋绑扎完成，现场复核合格"
        assert uploaded["exif_data"]["mobile_location"] == {
            "latitude": 6.5244,
            "longitude": 3.3792,
            "accuracy": 8.5,
            "source": "browser_geolocation",
        }
    finally:
        if image_id:
            client.delete(f"{BASE}/images/{image_id}", headers=headers)
        client.delete(f"{BASE}/projects/{project_id}?force=true", headers=headers)


def test_mobile_upload_rejects_partial_location(client: TestClient):
    token = _login(client)
    response = client.post(
        f"{BASE}/images/upload",
        headers=_headers(token),
        data={"latitude": "6.5244"},
        files={"files": ("mobile-capture.jpg", _jpeg_bytes(), "image/jpeg")},
    )
    assert response.status_code == 422
    assert "经纬度必须同时提供" in response.json()["message"]
