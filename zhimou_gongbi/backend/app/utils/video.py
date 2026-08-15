"""视频工具 — ffmpeg 抽帧 / 首帧缩略图

依赖：imageio-ffmpeg（自带静态 ffmpeg 二进制，免系统安装）。
用途：短视频/无人机航拍识别时抽取关键帧，交给既有图片多模态识别管线逐帧识别后聚合。
"""
import os
import re
import shutil
import subprocess
import tempfile

import imageio_ffmpeg

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}

_TIMEOUT = 60


def get_ffmpeg() -> str:
    """返回可用的 ffmpeg 可执行文件路径（imageio-ffmpeg 内置）"""
    return imageio_ffmpeg.get_ffmpeg_exe()


def _get_duration(ffmpeg: str, video_path: str) -> float | None:
    """解析视频时长（秒）；失败返回 None"""
    proc = subprocess.run(
        [ffmpeg, "-i", video_path, "-f", "null", "-"],
        capture_output=True, text=True, timeout=_TIMEOUT,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", proc.stderr or "")
    if not m:
        return None
    h, mi, s = (float(x) for x in m.groups())
    return h * 3600 + mi * 60 + s


def extract_video_frames(video_path: str, max_frames: int = 5) -> list[str]:
    """抽取视频关键帧（等间隔采样整段），返回临时 JPEG 文件路径列表。

    - 能拿到时长：按 25%..75% 均分采样 max_frames 帧；
    - 拿不到时长：按固定时间点采样（覆盖前几秒）。
    任一帧失败自动跳过，至少返回 1 帧才算可用。
    """
    ffmpeg = get_ffmpeg()
    out_dir = tempfile.mkdtemp(prefix="zhimou_vid_")
    duration = _get_duration(ffmpeg, video_path)

    if duration and duration > 1.0:
        offsets = [duration * (0.15 + 0.7 * i / max(max_frames - 1, 1)) for i in range(max_frames)]
    else:
        offsets = [0.5 + i * 1.2 for i in range(max_frames)]

    paths: list[str] = []
    for i, t in enumerate(offsets):
        out = os.path.join(out_dir, f"frame_{i}.jpg")
        proc = subprocess.run(
            [ffmpeg, "-y", "-ss", f"{t:.2f}", "-i", video_path, "-frames:v", "1", "-q:v", "2", out],
            capture_output=True, timeout=_TIMEOUT,
        )
        if proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0:
            paths.append(out)
    return paths


def generate_video_thumbnail(file_bytes: bytes, thumb_path: str) -> str | None:
    """从视频字节取首帧生成缩略图（JPEG）；失败返回 None"""
    fd, tmp = tempfile.mkstemp(suffix=".mp4")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(file_bytes)
        ffmpeg = get_ffmpeg()
        proc = subprocess.run(
            [ffmpeg, "-y", "-i", tmp, "-frames:v", "1", "-vf", "scale='min(480,iw)':-2", "-q:v", "3", thumb_path],
            capture_output=True, timeout=_TIMEOUT,
        )
        if proc.returncode == 0 and os.path.exists(thumb_path) and os.path.getsize(thumb_path) > 0:
            return thumb_path
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
