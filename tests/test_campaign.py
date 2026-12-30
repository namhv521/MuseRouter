import asyncio
import json

import pytest

from muse2api.services import campaign as c


def test_sources():
    assert c.source("https://youtube.com/@abc").endswith("/@abc/shorts")
    assert c.source("https://www.facebook.com/abc").endswith("/abc/reels")
    assert c.source("https://www.tiktok.com/@abc").endswith("@abc")
    for url in (
        "https://localhost/foo",
        "https://youtube.com.evil/foo",
        "https://www.facebook.com/redirect?url=foo",
    ):
        with pytest.raises(ValueError):
            c.source(url)
    with pytest.raises(ValueError):
        c.Plan(urls=["https://youtube.com/@abc"], count=51)


def test_complete_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(
        c,
        "samples",
        lambda url, n: ([{"url": url, "title": "reference"}], ["data:image/jpeg;base64,AA=="]),
    )
    calls = []

    async def chat(prompt, images):
        if images:
            return "Chuyển cảnh nhanh"
        start = len(calls) * 2
        calls.append(prompt)
        return json.dumps(
            [
                {
                    "title": f"Truyện {i}",
                    "cast": "An áo đỏ",
                    "scenes": [
                        {"text": f"Câu chuyện {i} cảnh {n}", "visual": "An đi bộ"} for n in range(8)
                    ],
                }
                for i in (start, start + 1)
            ]
        )

    videos = []

    async def video(**kw):
        videos.append(kw)
        return {"id": str(len(videos))}

    def lookup(i):
        return {"status": "completed"}

    def join(parts):
        assert len(parts) == 2
        return {"url": "/v1/media/test.mp4"}

    plan = c.Plan(urls=["https://youtube.com/@abc"], count=30, scenes=8, render=True)
    job = c.new_job(plan)

    async def run():
        await c.process(job, chat, video, lookup, join)
        assert job["status"] == "done", job.get("error")
        await c.process(c.read(job["id"]), chat, video, lookup, join)

    asyncio.run(run())
    assert len(calls) == 15 and len(videos) == 60
    assert all(v["model"] == "muse-video" and v["duration"] == 16 for v in videos)
    assert len(c.read(job["id"])["episodes"]) == 30


def test_frames(tmp_path):
    import shutil

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    clip = tmp_path / "test.mp4"
    c.command("ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:d=2", clip)
    assert c.sheet(clip, 2).startswith(b"\xff\xd8")


def test_pause_and_odd_count(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "ROOT", tmp_path)
    job = c.new_job(c.Plan(urls=["https://www.facebook.com/test"], count=31, scenes=8, render=False))
    job["analyses"] = [{"source": job["plan"]["urls"][0], "analysis": "test"}]
    c.active[job["id"]] = {"stop": True}
    asyncio.run(c.process(job, None, None, None, None))
    assert c.read(job["id"])["status"] == "paused"

    async def chat(prompt, images):
        pos = len(job["episodes"])
        return json.dumps(
            [
                dict(title=str(i), cast="Nam", scenes=[dict(text=str(i), visual="A")] * 8)
                for i in range(pos, min(31, pos + 2))
            ]
        )

    asyncio.run(c.process(job, chat, None, None, None))
    assert job["status"] == "done" and len(job["episodes"]) == 31


def test_duplicate():
    ep = dict(title="Hi", cast="A", scenes=[dict(text="Mở đầu", visual="A")] * 4)
    with pytest.raises(ValueError):
        c.parse_batch(json.dumps([ep, ep]), 2, 4, [])


def test_local_frames_removed_after_analysis(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "ROOT", tmp_path)
    job = c.new_job(c.Plan(frames=[dict(name="test.mp4", jpeg="data:image/jpeg;base64,/9j/AAAA")]))

    async def chat(prompt, images):
        if images:
            assert len(images) == 1
            return "Phim ngắn"
        raise ValueError("test stop")

    asyncio.run(c.process(job, chat, None, None, None))
    assert job["status"] == "error"
    assert len(job["analyses"]) == 1
    assert not list(tmp_path.glob("*.frames"))
    assert "/9j/" not in json.dumps(c.read(job["id"]))


def test_tiktok_embed_only_uses_requested_creator(monkeypatch):
    url = "https://www.tiktok.com/@a.b"

    class Page:
        text = "".join(
            f'<a href="{link}">'
            for link in (
                url + "/video/12?refer=x",
                url + "/video/12",
                "https://www.tiktok.com/@axb/video/34",
                url + "/video/56",
                url + "/video/78",
            )
        )

        def raise_for_status(self):
            pass

    def get(link, **kwargs):
        assert link == "https://www.tiktok.com/embed/@a.b"
        return Page()

    monkeypatch.setattr(c.httpx, "get", get)
    monkeypatch.setattr(c, "command", lambda *args: pytest.fail("unexpected playlist lookup"))
    assert c.discover(url, 2) == [url + "/video/12", url + "/video/56"]


def test_tiktok_empty_embed_uses_playlist(monkeypatch):
    url = "https://www.tiktok.com/@abc"
    page = c.httpx.Response(200, request=c.httpx.Request("GET", url))
    monkeypatch.setattr(c.httpx, "get", lambda *a, **kw: page)
    monkeypatch.setattr(c, "command", lambda *args: b'{"id":"123"}')
    assert c.discover(url, 1) == [url + "/video/123"]


def test_tiktok_skips_failed_clip_and_stops_at_limit(monkeypatch):
    url = "https://www.tiktok.com/@abc"
    links = [url + "/video/" + str(i) for i in range(4)]
    calls = []

    def download(*args):
        calls.append(args[-1])
        assert "/b[height<=1280]" in args[args.index("-f") + 1]
        if len(calls) == 1:
            raise c.subprocess.CalledProcessError(1, "yt-dlp")
        args[args.index("-o") + 1].touch()
        return b'{"duration":30}'

    monkeypatch.setattr(c, "discover", lambda url, limit: links[:limit])
    monkeypatch.setattr(c, "command", download)
    monkeypatch.setattr(c, "sheet", lambda path, duration: b"jpeg")
    refs, images = c.samples(url, 2)
    assert calls == links[:3]
    assert [ref["url"] for ref in refs] == links[1:3]
    assert len(images) == 2


def test_series_via_studio(client, admin, monkeypatch, tmp_path):
    import time
    from unittest.mock import AsyncMock

    monkeypatch.setattr(c, "ROOT", tmp_path)
    mock = AsyncMock(side_effect=["Phân tích hình ảnh", json.dumps([{
        "title": "Một buổi sáng", "cast": "An",
        "scenes": [{"text": "An bước ra sân.", "visual": "Nắng"}] * 4,
    }])])
    monkeypatch.setattr(client.app.state.services.gateway, "chat_complete", mock)
    base = "/admin/studio/campaigns"
    response = client.post(base, headers=admin, json={
        "frames": [{"jpeg": "data:image/jpeg;base64,/9j/AAAA", "name": "clip.mp4"}],
        "count": 1, "scenes": 4,
    })
    assert response.status_code == 200
    for _ in range(30):
        job = client.get(base + "/" + response.json()["id"], headers=admin).json()
        if job["status"] == "done":
            break
        time.sleep(0.05)
    assert job["status"] == "done", job.get("error")
    assert len(job["episodes"]) == 1 and not job["plan"]["render"]
    assert not list(tmp_path.glob("*.frames"))
    assert not client.app.state.services.tasks.list()


@pytest.mark.parametrize("scenes", [32, 36, 40, 44])
def test_long_series(tmp_path, monkeypatch, scenes):
    monkeypatch.setattr(c, "ROOT", tmp_path)
    urls = ["https://youtube.com/@abc"]
    assert c.Plan(urls=urls).scenes == 36
    for invalid in (33, 48):
        with pytest.raises(ValueError):
            c.Plan(urls=urls, scenes=invalid)
    job = c.new_job(c.Plan(urls=urls, count=2, scenes=scenes, render=True))
    job["analyses"] = [{"source": job["plan"]["urls"][0], "analysis": "test"}]
    videos = []

    async def chat(prompt, images):
        i = len(job["episodes"])
        return json.dumps([dict(title=str(i), cast="An", scenes=[
            dict(text=f"{i}.{n}", visual="An") for n in range(scenes)
        ])])

    async def video(**kw):
        videos.append(kw)
        return {"id": str(len(videos))}

    def join(parts):
        assert len(parts) == scenes // 4
        i = len(videos) // len(parts) - 1
        assert [line for part in parts for line in part["lines"]] == [
            f"{i}.{n}" for n in range(scenes)
        ]
        return {"url": f"/v1/media/{i}.mp4"}

    asyncio.run(c.process(job, chat, video, lambda _: {"status": "completed"}, join))
    assert job["status"] == "done", job["error"]
    assert sum(v["duration"] for v in videos) == 2 * scenes * 4
