from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse

from playwright.async_api import Download

LOGGER = logging.getLogger(__name__)


@dataclass
class DownloadManager:
    downloads_dir: Path

    async def process(self, download: Download) -> None:
        try:
            destination = self._reserve_destination(download)
            LOGGER.info(
                "Download event: url=%s suggested=%s resolved=%s",
                download.url,
                download.suggested_filename,
                destination.name,
            )

            await self._save_download(download, destination)

            failure = await download.failure()
            if failure:
                LOGGER.error("Download failed for %s: %s", destination.name, failure)
                return

            size = destination.stat().st_size if destination.exists() else "missing"
            LOGGER.info("Download saved to %s (size=%s)", destination, size)
        except Exception as exc:
            LOGGER.error("Failed to process download %s: %s", download.suggested_filename, exc, exc_info=True)

    async def _save_download(self, download: Download, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            await download.save_as(str(destination))
        except Exception as primary_error:
            LOGGER.error("download.save_as failed for %s: %s", destination, primary_error)

            source = await self._download_temp_path(download)
            if not source or not source.exists():
                raise RuntimeError("Download completed but no artifact path is available.")

            LOGGER.warning("Falling back to copying %s -> %s", source, destination)
            shutil.copy2(source, destination)

        await self._cleanup_download_artifact(download, destination)

    async def _download_temp_path(self, download: Download) -> Optional[Path]:
        try:
            path_str = await download.path()
        except Exception as exc:
            LOGGER.debug("download.path() raised: %s", exc)
            return None
        if not path_str:
            return None
        candidate = Path(path_str)
        LOGGER.debug("download.path() returned %s", candidate)
        return candidate

    async def _cleanup_download_artifact(self, download: Download, destination: Path) -> None:
        source = await self._download_temp_path(download)
        if not source or source == destination:
            return
        if source.exists():
            try:
                source.unlink()
            except Exception as cleanup_error:
                LOGGER.debug("Unable to remove original download artifact %s: %s", source, cleanup_error)

    def _choose_filename(self, download: Download) -> str:
        suggestion = (download.suggested_filename or "").strip()
        url_parts = urlparse(download.url or "")

        query_name = self._filename_from_query(url_parts)
        path_name = Path(unquote(url_parts.path or "")).name.strip()

        candidates = (suggestion, query_name, path_name)

        LOGGER.debug(
            "Choosing download filename: url=%s suggestion=%r query=%r path=%r",
            download.url,
            suggestion,
            query_name,
            path_name,
        )

        for candidate in candidates:
            uuid_like = self._looks_like_uuid(candidate) if candidate else None
            if candidate and not uuid_like:
                LOGGER.debug("Selected candidate %r for download filename.", candidate)
                return Path(candidate).name or "download"
            LOGGER.debug(
                "Discarding candidate %r (empty=%s uuid_like=%s).",
                candidate,
                not bool(candidate),
                uuid_like,
            )

        if suggestion:
            LOGGER.debug("Falling back to suggestion %r despite UUID-like content.", suggestion)
            return Path(suggestion).name or "download"
        if query_name:
            LOGGER.debug("Falling back to query-derived name %r.", query_name)
            return Path(query_name).name or "download"
        if path_name:
            LOGGER.debug("Falling back to path-derived name %r.", path_name)
            return Path(path_name).name or "download"
        LOGGER.debug("No suitable candidates found; using generic 'download'.")
        return "download"

    def _reserve_destination(self, download: Download) -> Path:
        base = self.downloads_dir / self._choose_filename(download)
        base.parent.mkdir(parents=True, exist_ok=True)

        destination = base
        counter = 1
        while destination.exists():
            destination = base.with_name(f"{base.stem}_{counter}{base.suffix}")
            counter += 1
        if destination != base:
            LOGGER.warning("Destination %s already existed; using %s instead.", base, destination)
        return destination

    @staticmethod
    def _filename_from_query(url_parts) -> str:
        if not url_parts.query:
            return ""
        query = parse_qs(url_parts.query)
        for key in ("filename", "file", "name", "download"):
            values = query.get(key)
            if values:
                value = Path(unquote(values[0])).name.strip()
                if value:
                    return value
        return ""

    @staticmethod
    def _looks_like_uuid(filename: str) -> bool:
        name = Path(filename).stem.lower()
        match = bool(
            re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", name)
            or re.fullmatch(r"[0-9a-f]{32}", name)
        )
        LOGGER.debug("UUID heuristic for %r -> %s", filename, match)
        return match
