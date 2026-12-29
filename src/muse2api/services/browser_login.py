"""Interactive sign-in in a fresh local browser, never a user's existing profile."""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Awaitable, Callable

import httpx
from playwright.async_api import Error, async_playwright

from ..accounts.model import Account
from ..config import Settings
from ..drivers.browser.chromium import find_chromium
from ..errors import InvalidRequest, UpstreamAuthError
from ..upstream import muse


async def browser_login(settings: Settings, label: str,
                        disconnected: Callable[[], Awaitable[bool]]) -> Account:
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
