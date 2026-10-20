// 截图脚本共用：无头 Edge 的用户数据目录放系统临时目录，用完删掉。
// 以前放在输出目录里（_edge、_edge_<端口>），每次留下几百 MB，随目录复制越积越多（RJ 2026-10-13 清出 9 GB）。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const makeProfile = (tag) => fs.mkdtempSync(path.join(os.tmpdir(), `zb_${tag}_edge_`));

// Edge 进程树刚结束时文件可能还被占着，重试几次
export async function removeProfile(dir) {
  for (let i = 0; i < 10; i++) {
    try { fs.rmSync(dir, { recursive: true, force: true }); return; } catch (_) { await new Promise((r) => setTimeout(r, 500)); }
  }
}
