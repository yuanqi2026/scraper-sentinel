from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

from .models import MonitorConfig


@dataclass
class CapturedContent:
    raw: bytes
    text: str
    content_type: str
    final_url: Optional[str] = None


class CaptureError(RuntimeError):
    pass


def capture(config: MonitorConfig) -> CapturedContent:
    if config.source_type == "file":
        path = Path(config.path or "")
        if not path.is_absolute():
            # Config loader resolves the store path, but keeps relative source paths
            # relative to the process. CLI resolves them before calling capture.
            path = Path.cwd() / path
        if not path.exists():
            raise CaptureError(f"Source file not found: {path}")
        raw = path.read_bytes()
        return CapturedContent(raw=raw, text=_decode(raw), content_type="text/html")

    if config.source_type == "url":
        headers = {
            "User-Agent": "ScraperSentinel/0.1 (+https://github.com/yuanqi2026/scraper-sentinel)",
            **config.headers,
        }
        try:
            response = httpx.get(
                config.url,
                headers=headers,
                follow_redirects=True,
                timeout=config.timeout,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise CaptureError(f"HTTP capture failed: {exc}") from exc
        return CapturedContent(
            raw=response.content,
            text=response.text,
            content_type=response.headers.get("content-type", ""),
            final_url=str(response.url),
        )

    if config.source_type == "command":
        try:
            proc = subprocess.run(
                config.command or [],
                capture_output=True,
                timeout=config.timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CaptureError(f"Command capture failed: {exc}") from exc
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise CaptureError(
                f"Source command exited with {proc.returncode}: {stderr[:500]}"
            )
        if not proc.stdout.strip():
            raise CaptureError("Source command returned empty stdout")
        return CapturedContent(
            raw=proc.stdout,
            text=_decode(proc.stdout),
            content_type="application/json"
            if config.extraction_format == "json"
            else "text/html",
        )

    raise CaptureError(f"Unsupported source type: {config.source_type}")


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")

