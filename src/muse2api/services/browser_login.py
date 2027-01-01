"""Interactive sign-in in a fresh local browser, never a user's existing profile."""

from __future__ import annotations

import asyncio
import re
import shutil
import time
from collections.abc import Awaitable, Callable

import httpx
from playwright.async_api import Error, Page, async_playwright
from playwright.async_api import TimeoutError as BrowserTimeout

from ..accounts.model import Account
from ..config import Settings
from ..drivers.browser.chromium import find_chromium
from ..errors import InvalidRequest, UpstreamAuthError, UpstreamError
from ..upstream import muse


async def start_email_step(page: Page, address: str) -> None:
    """One interactive sign-in request. Leave verification entirely to the user."""
    field = page.get_by_role("textbox", name=re.compile("email|e-mail", re.I))
    try:
        await field.wait_for(state="visible", timeout=30000)
        if page.url.split("?")[0].rstrip("/") != muse.SITE:
            raise InvalidRequest("Unexpected sign-in page. Check the browser.")
        await field.fill(address, timeout=5000)
        button = page.get_by_role("button", name=re.compile(r"^(Continue|Tiếp tục)$", re.I))
        await button.click(timeout=10000)
    except BrowserTimeout:
        # Keep the window open for manual completion without submitting again.
        return


async def manual_stage(page: Page) -> str:
    """Observe labels only. Leave all verification inputs to the account owner."""
    if not page.url.startswith(muse.SITE + "/"):
        return "check"
    for stage, pattern in (
        ("birthday", "birthday|ngày sinh"),
        ("human", "confirm you.re human|xác nhận bạn là con người"),
        ("selfie", "verification selfie|ảnh tự chụp"),
        ("card", "confirm it.s you with a card|xác minh bằng thẻ"),
        ("waiting", "enter your code|nhập mã"),
    ):
        if await page.get_by_role("heading", name=re.compile(pattern, re.I)).first.is_visible():
            return stage
    if await page.locator('input[autocomplete="one-time-code"]:visible').count():
        return "waiting"
    return "check"


async def browser_login(settings: Settings, label: str,
                        disconnected: Callable[[], Awaitable[bool]], *,
                        progress: dict[str, str] | None = None) -> Account:
    try:
        executable = find_chromium(settings.chromium_path)
        async with async_playwright() as pw:
            # An empty path asks Playwright to create and dispose a temporary profile.
            context = await pw.chromium.launch_persistent_context(
                "", executable_path=shutil.which(executable) or executable, headless=False, chromium_sandbox=True,
                proxy={"server": settings.browser_proxy} if settings.browser_proxy else None,
            )
            try:
                page = context.pages[0]
                await page.goto(muse.SITE, wait_until="domcontentloaded")
                if progress is None:
                    progress = {}
                if progress.get("email") and not await disconnected():
                    await start_email_step(page, progress["email"])
                next_check = 0.0
                while context.pages and not await disconnected():
                    stage = await manual_stage(context.pages[0])
                    if stage != "check":
                        progress["stage"] = stage
                        await asyncio.sleep(2)
                        continue
                    entries = await context.cookies([muse.SITE])
                    jar = {c["name"]: c["value"] for c in entries}
                    if muse.missing_session_cookies(jar):
                        progress["stage"] = "check"
                    elif time.monotonic() >= next_check:
                        progress["stage"] = "checking"
                        try:
                            info = await muse.renew_session(jar, wake_vm=False)
                        except UpstreamAuthError:
                            progress["stage"] = "reauth"
                        except (httpx.HTTPError, UpstreamError):
                            progress["stage"] = "retry"
                        else:
                            if not context.pages or await disconnected():
                                raise InvalidRequest("Sign-in cancelled.")
                            if info.ok:
                                expires = {c["name"]: int(c["expires"]) for c in entries
                                           if c["expires"] > 0}
                                return Account(label=label, cookies=info.cookies,
                                               meta={**info.meta, "renewed_at": time.time()},
                                               cookie_expires={**expires, **info.cookie_expires})
                            progress["stage"] = "pending"
                        next_check = time.monotonic() + 15
                    await asyncio.sleep(2)
                raise InvalidRequest("Sign-in cancelled.")
            finally:
                await context.close()
    except (FileNotFoundError, Error) as exc:
        raise InvalidRequest("Browser closed or unavailable. Check the local Chrome installation.") from exc
