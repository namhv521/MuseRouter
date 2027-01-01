"""Interactive sign-in in a fresh local browser, never a user's existing profile."""

from __future__ import annotations

import asyncio
import re
import shutil
from collections.abc import Awaitable, Callable

import httpx
from playwright.async_api import Error, Page, async_playwright
from playwright.async_api import TimeoutError as BrowserTimeout

from ..accounts.model import Account
from ..config import Settings
from ..drivers.browser.chromium import find_chromium
from ..errors import InvalidRequest, UpstreamAuthError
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
        raise InvalidRequest("Check the sign-in form in Chrome. No automatic retry.") from None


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
                await context.pages[0].goto(muse.SITE, wait_until="commit")
                if progress and not await disconnected():
                    page = context.pages[0]
                    await start_email_step(page, progress["email"])
                    progress["stage"] = "submitted"
                    try:
                        await page.locator(
                            'input[autocomplete="one-time-code"], input[inputmode="numeric"], '
                            'input[name*="code" i], input[aria-label*="code" i], input[aria-label*="mã" i]'
                        ).first.wait_for(state="visible", timeout=15000)
                        progress["stage"] = "waiting"
                    except BrowserTimeout:
                        progress["stage"] = "check"
                while context.pages and not await disconnected():
                    entries = await context.cookies([muse.SITE])
                    jar = {c["name"]: c["value"] for c in entries}
                    if not muse.missing_session_cookies(jar):
                        try:
                            info = await muse.renew_session(jar, wake_vm=False)
                        except UpstreamAuthError:
                            raise InvalidRequest("Muse rejected this session. Sign in again.") from None
                        if not context.pages or await disconnected():
                            raise InvalidRequest("Sign-in cancelled.")
                        if info.ok:
                            expires = {c["name"]: int(c["expires"]) for c in entries
                                       if c["expires"] > 0}
                            return Account(label=label, cookies=info.cookies,
                                           cookie_expires={**expires, **info.cookie_expires})
                    await asyncio.sleep(2)
                raise InvalidRequest("Sign-in cancelled.")
            finally:
                await context.close()
    except (FileNotFoundError, Error) as exc:
        raise InvalidRequest("Browser closed or unavailable. Check the local Chrome installation.") from exc
    except httpx.HTTPError as exc:
        raise InvalidRequest("Could not verify the Muse session. Check your connection.") from exc
