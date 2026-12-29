import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from muse2api.api.routes import admin as routes
from muse2api.app import create_app
from muse2api.drivers.base import SessionInfo
from muse2api.errors import InvalidRequest
from muse2api.services import browser_login as login


@pytest.fixture
def window(monkeypatch):
    context = AsyncMock()
    context.pages = [AsyncMock()]
    context.cookies.return_value = [
        {"name": name, "value": "test-secret", "expires": 1234}
        for name in login.muse.SESSION_COOKIES
    ]
    launcher = AsyncMock(return_value=context)
    manager = MagicMock()
    manager.__aenter__.return_value.chromium.launch_persistent_context = launcher
    monkeypatch.setattr(login, "async_playwright", lambda: manager)
    monkeypatch.setattr(login, "find_chromium", lambda path: "chrome")
    return context, launcher


async def test_login_pool(settings, admin, auth, window, monkeypatch):
    context, launcher = window
    info = SessionInfo(ok=True, cookies={"hatch_sess": "rotated-secret"})
    monkeypatch.setattr(login.muse, "renew_session", AsyncMock(return_value=info))
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        path = "/admin/login-browser"
        payload = {"label": " Studio "}
        assert (await client.post(path, headers=auth, json=payload)).status_code == 401
        assert (await client.post(path, headers=admin, json={"label": " "})).status_code == 400
        launcher.assert_not_called()
        result = await client.post(path, headers=admin, json=payload)
        assert result.status_code == 200
        assert result.json()["label"] == "Studio"
        assert "secret" not in result.text
        assert app.state.services.pool.get(result.json()["id"]).cookies == info.cookies
    assert launcher.call_args.args == ("",)
    assert launcher.call_args.kwargs["headless"] is False
    context.cookies.assert_awaited_once_with([login.muse.SITE])
    context.close.assert_awaited_once()


async def test_disconnect_cleans_up(settings, window):
    context, _ = window
    with pytest.raises(InvalidRequest, match="cancelled"):
        await login.browser_login(settings, "A", AsyncMock(return_value=True))
    context.cookies.assert_not_called()
    context.close.assert_awaited_once()


async def test_login_timeout_releases_lock(settings, admin, monkeypatch):
    app = create_app(settings)
    monkeypatch.setattr(routes, "browser_login", AsyncMock(side_effect=asyncio.TimeoutError))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://localhost") as client:
        result = await client.post("/admin/login-browser", headers=admin, json={"label": "B"})
        assert result.status_code == 400
        assert not app.state.login_busy
        assert not app.state.services.pool.all()
