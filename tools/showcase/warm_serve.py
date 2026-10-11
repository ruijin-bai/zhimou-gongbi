"""预热用的演示实例：与 tools.demo_serve 相同（离线、演示日时钟），只是先装上仿真撰写（author），
这样逐页浏览时需要生成的简报、点评、画像等文字由仿真撰写给出，存进副本的缓存；之后用普通的 demo_serve 演示。
用法：python -m tools.showcase.warm_serve --data-dir data_showcase --port 8662 --day 2026-10-04
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    argv = sys.argv[1:]
    dd = argv[argv.index("--data-dir") + 1] if "--data-dir" in argv else str(ROOT / "data_showcase")
    os.environ.update(ZB_DATA_DIR=str(Path(dd).resolve()), ZB_SCHEDULER="0", ZB_DEV_LOGIN="1", ZB_AI_PROVIDER="mock", ZB_ENV_FILE=os.devnull)
    sys.path.insert(0, str(ROOT))
    from tools import demo_serve
    from tools.showcase import author
    author.install()
    sys.exit(demo_serve.main(argv))


if __name__ == "__main__":
    main()
