import asyncio
from unittest.mock import AsyncMock

import pytest

from muse2api.accounts.model import Account
from muse2api.core.models import resolve_model
from muse2api.drivers.browser.driver import BrowserDriver, Tab
from muse2api.errors import InvalidRequest


def test_no_silent_video_version_fallback():
    with pytest.raises(InvalidRequest, match="2.0"):
        resolve_model("muse-video-2.0", "video")
    assert resolve_model("muse-video", "video").id == "muse-video"


async def test_two_accounts_release_last_browser(settings, monkeypatch):
    settings.browser_on_demand = True
    settings.max_open_tabs = 2
    driver = BrowserDriver(settings)
    monkeypatch.setattr("muse2api.drivers.browser.driver.find_chromium", lambda _: "chrome")
    await driver.startup()
    assert not (await driver.health())["browser_running"]
    chrome = driver._chromium = AsyncMock()
    session = driver._browser = AsyncMock(closed=False)

    async def open_tab(account):
        return Tab(account.id, account.id, account.id, AsyncMock())

    monkeypatch.setattr(driver, "_open_tab", open_tab)
    a, b = await asyncio.gather(driver._checkout(Account()), driver._checkout(Account()))
    assert a.account_id != b.account_id
    waiting = asyncio.create_task(driver._checkout(Account()))
    await asyncio.sleep(0)
    assert not waiting.done()
    await driver._checkin(a)
    c = await asyncio.wait_for(waiting, 2)
    await driver._checkin(b)
    chrome.stop.assert_not_awaited()
    await driver._checkin(c)
    chrome.stop.assert_awaited_once()
    session.close.assert_awaited_once()
    assert (await driver.health())["tabs"] == 0


async def test_failed_open_releases_browser(settings):
    settings.browser_on_demand = True
    driver = BrowserDriver(settings)
    chrome = driver._chromium = AsyncMock()
    driver._open_tab = AsyncMock(side_effect=RuntimeError("start failed"))
    with pytest.raises(RuntimeError, match="start failed"):
        await driver._checkout(Account())
    chrome.stop.assert_awaited_once()
