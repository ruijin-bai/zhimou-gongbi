"""将手机录音逐段转为 DeepSeek ASR 接受的单声道 16 kHz PCM WAV。"""
from __future__ import annotations

import io
import wave
from collections.abc import Iterator

RATE = 16000
CHUNK_BYTES = RATE * 2 * 119  # 每段约 3.6 MiB，低于 8 MiB 和 120 秒上限。


class AudioConversionError(ValueError):
    """可向用户直接展示的录音处理提示。"""


def _wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(pcm)
    return buf.getvalue()


def wav_chunks(path: str) -> Iterator[bytes]:
    # 按需加载，避免离线模式或其他供应商因缺少音频组件而无法启动。
    try:
        import av
    except ImportError:
        raise AudioConversionError("缺少录音转码组件，请安装 requirements.txt 中的 av") from None

    pending = bytearray()
    try:
        with open(path, "rb") as source, av.open(source, options={
            "format_whitelist": "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,wav,ogg,mp3,flac,aac",
            "protocol_whitelist": "pipe",
        }) as container:
            if not container.streams.audio:
                raise ValueError("文件中没有音轨")
            converter = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                for part in converter.resample(frame):
                    pending.extend(bytes(part.planes[0])[:part.samples * 2])
                while len(pending) >= CHUNK_BYTES:
                    yield _wav(bytes(pending[:CHUNK_BYTES]))
                    del pending[:CHUNK_BYTES]
            for part in converter.resample(None):
                pending.extend(bytes(part.planes[0])[:part.samples * 2])
    except (av.error.FFmpegError, ValueError, OSError, EOFError):
        raise AudioConversionError("录音无法解码，请检查文件是否完整或重新录音") from None
    if pending:
        yield _wav(bytes(pending))
