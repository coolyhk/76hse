from __future__ import annotations

import asyncio
import random
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from playwright.async_api import Browser, BrowserContext, async_playwright

from app.config import settings
from scrapers.base import DEFAULT_HEADERS


class AntiBotBlockedError(RuntimeError):
    """Raised when a portal presents a CAPTCHA or anti-bot gate."""


ANTIBOT_MARKERS = (
    "cf-turnstile",
    "challenges.cloudflare.com",
    "verify you are human",
    "just a moment...",
    "g-recaptcha",
    "hcaptcha",
)


def check_for_antibot(html_or_title: str, status_code: int | None = None) -> None:
    lower = (html_or_title or "").lower()
    if status_code in (403, 429, 503):
        for marker in ANTIBOT_MARKERS:
            if marker in lower:
                raise AntiBotBlockedError(
                    f"Blocked by anti-bot challenge (HTTP {status_code}, marker={marker})"
                )
    if "just a moment..." in lower and "cloudflare" in lower:
        raise AntiBotBlockedError("Blocked by Cloudflare anti-bot interstitial")


@asynccontextmanager
async def create_http_client(extra_headers: dict[str, str] | None = None) -> AsyncIterator[httpx.AsyncClient]:
    headers = {**DEFAULT_HEADERS, **(extra_headers or {})}
    async with httpx.AsyncClient(
        headers=headers,
        follow_redirects=True,
        timeout=httpx.Timeout(settings.scraper_http_timeout_sec),
    ) as client:
        yield client


@asynccontextmanager
async def create_playwright_context() -> AsyncIterator[BrowserContext]:
    async with async_playwright() as pw:
        browser: Browser = await pw.chromium.launch(headless=settings.playwright_headless)
        context = await browser.new_context(
            locale="zh-HK",
            user_agent=DEFAULT_HEADERS["User-Agent"],
            viewport={"width": 1440, "height": 900},
        )
        try:
            yield context
        finally:
            await context.close()
            await browser.close()


async def fetch_html_with_playwright(
    context: BrowserContext,
    url: str,
    wait_selector: str | None = None,
    extra_wait_ms: int = 2500,
) -> tuple[str, list[dict[str, Any]]]:
    """Render a page in headless Chromium with polite delay and capture JSON XHR payloads."""
    await asyncio.sleep(random.uniform(settings.scraper_min_delay_sec, settings.scraper_max_delay_sec))
    page = await context.new_page()
    captured_json: list[dict[str, Any]] = []

    async def handle_response(resp):
        try:
            ctype = resp.headers.get("content-type", "")
            if "json" in ctype and resp.status == 200:
                data = await resp.json()
                captured_json.append({"url": resp.url, "data": data})
        except Exception:
            pass

    page.on("response", handle_response)
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        status = resp.status if resp else None
        if wait_selector:
            try:
                await page.wait_for_selector(wait_selector, timeout=8000)
            except Exception:
                pass
        await page.wait_for_timeout(extra_wait_ms)
        html = await page.content()
        check_for_antibot(html[:8000], status_code=status)
        return html, captured_json
    finally:
        await page.close()
