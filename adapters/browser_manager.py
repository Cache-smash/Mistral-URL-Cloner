from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)


class BrowserManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._browser: Any = None
        self._context: Any = None

    async def get_context(self) -> Any:
        if self._context is not None:
            return self._context
        async with self._lock:
            if self._context is not None:
                return self._context
            from camoufox.async_ import AsyncCamoufox

            self._browser = AsyncCamoufox(headless=True)
            await self._browser.__aenter__()
            self._context = await self._browser.new_context()
            logger.info("Camoufox browser context started")
            return self._context

    async def render_html(self, url: str, referer: str | None = None) -> str:
        context = await self.get_context()
        page = await context.new_page()
        try:
            if referer:
                await page.set_extra_http_headers({"referer": referer})
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            await page.wait_for_timeout(1500)
            return await page.content()
        finally:
            await page.close()

    async def fetch_bytes(self, url: str, referer: str | None = None) -> tuple[bytes, str]:
        context = await self.get_context()
        headers = {"Referer": referer} if referer else {}
        try:
            response = await context.request.get(url, headers=headers, timeout=30_000)
            if response.ok:
                return await response.body(), response.headers.get("content-type", "")
        except Exception as exc:  # pragma: no cover - browser fallback path
            logger.debug("Browser request fallback for %s: %s", url, type(exc).__name__)
        page = await context.new_page()
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            if response is None:
                raise RuntimeError("No response from browser navigation")
            return await response.body(), response.headers.get("content-type", "")
        finally:
            await page.close()

    async def close(self) -> None:
        async with self._lock:
            if self._browser is not None:
                await self._browser.__aexit__(None, None, None)
                self._browser = None
                self._context = None
                logger.info("Camoufox browser context stopped")


browser_manager = BrowserManager()
