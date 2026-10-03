"""live_api 运行态后端解析 —— 端口自动探测 + 地址/凭据环境变量覆盖。

本模块被 `tests/test_project_isolation.py` 与 `tests/test_user_multi_project.py` 复用，
统一解决「运行态后端端口不固定」导致的连接失败（原先硬编码 8001，而本地实跑在 8000）。

- 地址解析 `resolve_base_url()`：优先 ZHIMOU_API_BASE 覆盖，否则探测 8000/8001/8002。
- 登录凭据 `LIVE_USER` / `LIVE_PASS`：**默认对齐演示/走查库**（technician / Zhimou@2026），
  可用 ZHIMOU_LIVE_USER / ZHIMOU_LIVE_PASS 环境变量覆盖。

地址解析优先级：
  1. 环境变量 ZHIMOU_API_BASE 显式覆盖（最高优先，便于 CI / 指定实例）。
  2. 否则依次探测 8000 → 8001 → 8002 端口的 /api/v1/health，命中即返回该端口 /api/v1 地址。
  3. 全部探测失败则抛出清晰的人话错误，避免 pytest 报一堆晦涩的 ConnectionError。
"""

import os

import httpx

# 候选端口顺序：本地开发默认 8000，次之 8001 / 8002（多实例场景）。
DEFAULT_CANDIDATE_PORTS = (8000, 8001, 8002)

# 运行态后端登录凭据：默认对齐「演示/走查库」（technician / Zhimou@2026），
# 可用环境变量覆盖（CI 或临时换账号时用）。
# 注意：演示库 admin 等其它账号凭据仍由各测试文件自行硬编码，本常量仅用于
# 需要「演示标准账号」登录的用例（如技术员隔离走查）。
LIVE_USER = os.getenv("ZHIMOU_LIVE_USER", "technician")
LIVE_PASS = os.getenv("ZHIMOU_LIVE_PASS", "Zhimou@2026")


def _probe_port(port: int, timeout: float = 0.6) -> bool:
    """用一次健康检查 GET 判定该端口是否有运行态后端。

    优先探测本后端真实健康检查路径 /api/v1/health（命中返回 200 即确认是本后端）；
    若根路径 /health 也接受（部分部署形态），同样视为存活。
    只要能拿到任何 HTTP 响应即视为端口存活——关心的是「端口在响应 HTTP 请求」。
    """
    candidates = (f"http://localhost:{port}/api/v1/health", f"http://localhost:{port}/health")
    for url in candidates:
        try:
            resp = httpx.get(url, timeout=timeout)
            if resp.status_code < 600:
                return True
        except (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.HTTPError,
            OSError,
        ):
            continue
    return False


def resolve_base_url(candidate_ports=DEFAULT_CANDIDATE_PORTS) -> str:
    """解析运行态后端 /api/v1 基址。

    - 若设置了 ZHIMOU_API_BASE 环境变量，直接采用（去除结尾斜杠）。
    - 否则自动探测候选端口；命中返回对应 /api/v1 基址。
    - 均无响应则抛出清晰错误。
    """
    env = os.getenv("ZHIMOU_API_BASE")
    if env:
        return env.rstrip("/")

    for port in candidate_ports:
        if _probe_port(port):
            return f"http://localhost:{port}/api/v1"

    ports_str = "/".join(str(p) for p in candidate_ports)
    raise RuntimeError(
        "未找到运行态后端：已依次探测端口 " + ports_str + " 的 /health 均无响应。"
        "请先启动后端（uvicorn app.main:app），"
        "或设置环境变量 ZHIMOU_API_BASE 指向运行态后端，例如：\n"
        "  ZHIMOU_API_BASE=http://localhost:8000/api/v1 pytest <用例>"
    )
