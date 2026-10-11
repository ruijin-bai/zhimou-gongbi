"""预览实例自动刷新：默认不生效；ZB_DEV_RELOAD=1 时首页注入脚本、版本接口随静态文件变化。"""
import os
import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.routers import devreload


def test_off_by_default():
    c = TestClient(app)
    assert devreload._TAG not in c.get("/").text
    assert c.get("/api/dev/reload").status_code == 404


def test_on_injects_and_tracks(monkeypatch):
    tmp_path = Path(tempfile.mkdtemp(prefix="zb_devreload_"))
    (tmp_path / "index.html").write_text("<html><body><p>x</p></body></html>", encoding="utf-8")
    css = tmp_path / "a.css"
    js = tmp_path / "a.js"
    css.write_text("a{}")
    js.write_text("1")
    monkeypatch.setattr(devreload, "STATIC", tmp_path)
    monkeypatch.setenv("ZB_DEV_RELOAD", "1")

    fake = FastAPI()

    @fake.get("/")
    def plain():
        return "plain"

    devreload.register(fake)
    c = TestClient(fake)
    home = c.get("/").text
    assert devreload._TAG + "\n</body>" in home and "window.__ZB_DEV=" in home
    assert "location.reload" in c.get("/api/dev/reload.js").text

    v1 = devreload.stamp()
    os.utime(css, ns=(css.stat().st_atime_ns, css.stat().st_mtime_ns + 10**9))
    v2 = devreload.stamp()
    assert v2["css"] != v1["css"] and v2["page"] == v1["page"] and v2["boot"] == v1["boot"]
    os.utime(js, ns=(js.stat().st_atime_ns, js.stat().st_mtime_ns + 10**9))
    assert devreload.stamp()["page"] != v2["page"]
