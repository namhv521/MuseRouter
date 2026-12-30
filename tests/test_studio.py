import time

import pytest


@pytest.mark.parametrize("path", ["chat", "images", "videos"])
def test_studio_admin_only(client, auth, path):
    assert client.post("/admin/studio/" + path, headers=auth, json={"prompt": "demo"}).status_code == 401


def test_studio_routes(client, admin):
    messages = [{"role": "user", "content": "hello"}]
    chat = client.post("/admin/studio/chat", headers=admin, json={"messages": messages})
    assert chat.json()["choices"][0]["message"]["content"]
    for path, model in [("images", "muse-image"), ("videos", "muse-video")]:
        job = client.post("/admin/studio/" + path, headers=admin, json={
            "prompt": "paper boat", "model": model, "async": True, "size": "9:16",
        }).json()
        for _ in range(40):
            items = client.get("/admin/tasks", headers=admin).json()["data"]
            task = next(t for t in items if t["id"] == job["id"])
            if task["status"] == "succeeded":
                break
            time.sleep(0.05)
        assert task["status"] == "succeeded"
        result = task["result"]
        url = result["url"] if path == "videos" else result["data"][0]["url"]
        assert client.get(url).content
