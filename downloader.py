import asyncio
import ipaddress
import re
import shutil
import socket
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from yt_dlp.utils import DownloadError

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


class DownloadFailed(Exception):
    """Ошибка с сообщением, безопасным для показа пользователю."""


@dataclass
class MediaFile:
    path: Path
    title: str
    duration: int | None
    workdir: Path

    def cleanup(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


def extract_url(text: str) -> str | None:
    match = URL_RE.search(text)
    return match.group(0) if match else None


async def is_public_url(url: str) -> bool:
    """Защита от SSRF: запрещаем localhost и приватные сети."""
    host = urlparse(url).hostname
    if not host:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False
    return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)


def _build_opts(fmt: str, workdir: Path, max_bytes: int, max_duration: int) -> dict:
    def match_filter(info, *, incomplete=False):
        duration = info.get("duration")
        if duration and duration > max_duration:
            return f"Видео длиннее {max_duration // 60} мин."
        return None

    opts = {
        "outtmpl": str(workdir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "match_filter": match_filter,
        "max_filesize": max_bytes,
        "socket_timeout": 30,
        "retries": 3,
    }
    if fmt == "mp3":
        opts.update(
            format="bestaudio/best",
            postprocessors=[
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ],
        )
    else:
        limit = f"[filesize<{max_bytes}]"
        approx = f"[filesize_approx<{max_bytes}]"
        # Сначала пытаемся уложиться в лимит Telegram, при этом берём лучшее качество.
        opts.update(
            format=(
                f"bv*[ext=mp4][vcodec^=avc]{limit}+ba[ext=m4a]/"
                f"bv*[ext=mp4][vcodec^=avc]{approx}+ba[ext=m4a]/"
                f"b[ext=mp4]{limit}/b[ext=mp4]{approx}/"
                f"bv*{approx}+ba/b{approx}/worst"
            ),
            merge_output_format="mp4",
        )
    return opts


def _download_sync(url: str, fmt: str, max_bytes: int, max_duration: int) -> MediaFile:
    workdir = Path(tempfile.mkdtemp(prefix="tgdl_"))
    try:
        with yt_dlp.YoutubeDL(_build_opts(fmt, workdir, max_bytes, max_duration)) as ydl:
            info = ydl.extract_info(url, download=True)
        if info is None:
            raise DownloadFailed("Не удалось получить информацию о медиа.")
        if "entries" in info:  # на случай плейлиста
            entries = [e for e in info["entries"] if e]
            if not entries:
                raise DownloadFailed("Медиа не найдено.")
            info = entries[0]

        ext = "mp3" if fmt == "mp3" else "mp4"
        files = sorted(workdir.glob(f"*.{ext}"), key=lambda p: p.stat().st_size, reverse=True)
        if not files:
            raise DownloadFailed(
                "Файл не получен: возможно, он превышает лимит размера или длительности."
            )
        path = files[0]
        if path.stat().st_size > max_bytes:
            raise DownloadFailed(
                f"Файл больше {max_bytes // 1024 // 1024} МБ — Telegram не позволит боту его отправить."
            )
        return MediaFile(path, info.get("title") or path.stem, info.get("duration"), workdir)
    except DownloadFailed:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except DownloadError as e:
        shutil.rmtree(workdir, ignore_errors=True)
        msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")
        raise DownloadFailed(msg[:300]) from e
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise


async def download(url: str, fmt: str, max_bytes: int, max_duration: int) -> MediaFile:
    return await asyncio.to_thread(_download_sync, url, fmt, max_bytes, max_duration)
