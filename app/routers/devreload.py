"""预览实例自动刷新：只在设置 ZB_DEV_RELOAD=1 时生效，正式实例（8602 等）不挂任何路由、不改首页。

- GET /：首页 index.html 末尾写入当前版本（window.__ZB_DEV）并注入 /api/dev/reload.js（路由插到最前，先于 main 里的首页路由匹配）。
- GET /api/dev/reload：返回 {boot, page, css}。boot 每次进程启动换一个（uvicorn --reload 改 .py 重启后变化），
  page 是 static 下非 CSS 文件的最新修改时间，css 是 CSS 文件的最新修改时间。
- 前端每秒查一次：boot/page 变了整页刷新（保留滚动位置），只有 css 变了就原地换样式表，不打断页面状态。
  走 /api/ 路径，Service Worker 不缓存。不需要登录，不读写业务数据。
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"
BOOT = uuid.uuid4().hex[:12]
_TAG = '<script src="/api/dev/reload.js"></script>'

RELOAD_JS = r"""(function () {
  'use strict';
  var KEY = 'zb-dev-scroll', last = window.__ZB_DEV || null, busy = false;  // 首页下发时的版本：后台标签页打开后才改的也能发现
  try {
    var y = sessionStorage.getItem(KEY);
    if (y !== null) {
      sessionStorage.removeItem(KEY);
      var t0 = Date.now();
      (function restore() {
        window.scrollTo(0, +y);
        if (Math.abs(window.scrollY - y) > 2 && Date.now() - t0 < 3000) setTimeout(restore, 150);
      })();
    }
  } catch (e) { /* 无痕模式等拿不到 sessionStorage：不恢复滚动 */ }

  function swapCss() {
    document.querySelectorAll('link[rel="stylesheet"]').forEach(function (l) {
      var u = new URL(l.href, location.href);
      if (u.origin !== location.origin) return;
      u.searchParams.set('_r', Date.now());
      var n = l.cloneNode();
      n.href = u.href;
      n.onload = n.onerror = function () { l.remove(); };
      l.after(n);
    });
  }

  function reload() {
    try { sessionStorage.setItem(KEY, String(window.scrollY)); } catch (e) { /* 同上 */ }
    location.reload();
  }

  async function tick() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      var r = await fetch('/api/dev/reload', { cache: 'no-store' });
      if (r.ok) {
        var v = await r.json();
        if (last && (v.boot !== last.boot || v.page !== last.page)) return reload();
        if (last && v.css !== last.css) swapCss();
        last = v;
      }
    } catch (e) { /* 服务重启中：下一秒再试 */ }
    busy = false;
  }

  var badge = document.createElement('div');
  badge.textContent = '预览版 · 自动刷新';
  badge.style.cssText = 'position:fixed;left:8px;bottom:8px;z-index:2147483647;pointer-events:none;'
    + 'font:12px/1.6 system-ui,sans-serif;padding:1px 8px;border-radius:999px;background:rgba(217,119,6,.92);color:#fff;';
  document.addEventListener('DOMContentLoaded', function () { document.body.appendChild(badge); });

  setInterval(tick, 1000);
  document.addEventListener('visibilitychange', tick);
  tick();
})();
"""


def enabled() -> bool:
    return os.environ.get("ZB_DEV_RELOAD", "").strip().lower() in {"1", "true", "yes", "on"}


def stamp() -> dict:
    page = css = 0
    for p in STATIC.rglob("*"):
        if p.is_file():
            m = p.stat().st_mtime_ns
            if p.suffix == ".css":
                css = max(css, m)
            else:
                page = max(page, m)
    return {"boot": BOOT, "page": str(page), "css": str(css)}


def register(app) -> None:
    if not enabled():
        return
    from fastapi.responses import HTMLResponse, Response

    cache = {"at": 0.0, "v": None}

    def reload_state():
        now = time.monotonic()
        if cache["v"] is None or now - cache["at"] > 0.3:  # 多人同时看时不必每个请求都扫一遍目录
            cache.update(at=now, v=stamp())
        return cache["v"]

    def reload_js():
        return Response(RELOAD_JS, media_type="application/javascript", headers={"Cache-Control": "no-store"})

    def index():
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        tag = "<script>window.__ZB_DEV=" + json.dumps(stamp()) + "</script>" + _TAG
        html = html.replace("</body>", tag + "\n</body>", 1) if "</body>" in html else html + tag
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    app.add_api_route("/api/dev/reload", reload_state, methods=["GET"], include_in_schema=False)
    app.add_api_route("/api/dev/reload.js", reload_js, methods=["GET"], include_in_schema=False)
    app.add_api_route("/", index, methods=["GET"], include_in_schema=False)
    app.router.routes.insert(0, app.router.routes.pop())  # 首页注入版必须先于 main 的首页路由匹配
