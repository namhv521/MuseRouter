"""Dashboard requests share the public API handlers, task store and account pool."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request

from ...core.media import load_image_ref
from ...drivers.base import ChatRequest, InputImage
from ...services import campaign, story_video
from ...services.container import Services
from ..deps import get_services, require_admin_key
from ..schemas import VideoCreateRequest
from . import chat, images, videos

router = APIRouter(
    prefix="/admin/studio", tags=["studio"], dependencies=[Depends(require_admin_key)]
)
router.add_api_route("/videos", videos.create_video, methods=["POST"])
router.add_api_route("/images", images.generate_images, methods=["POST"])
router.add_api_route("/chat", chat.chat_completions, methods=["POST"], response_model=None)
router.add_api_route("/videos/{task_id}", videos.get_video, methods=["GET"])
Service = Annotated[Services, Depends(get_services)]


def _lookup(svc, key):
    item = svc.tasks.get(key)
    if not item:
        return None
    url = (item.result or {}).get("url", "")
    status = {"succeeded": "completed", "cancelled": "failed"}.get(
        item.status.value, item.status.value
    )
    return {
        "kind": item.kind,
        "status": status,
        "error": (item.error or {}).get("message"),
        "result": {"filename": Path(urlsplit(url).path).name},
    }


@router.post("/assemble")
def assemble(body: story_video.Story, svc: Service):
    name = story_video.assemble(body, lambda key: _lookup(svc, key), svc.settings.media_dir)
    return {"url": f"/v1/media/{name}"}


def _launch(job, request, svc):
    async def analyze(prompt, images):
        refs = [InputImage(*(await load_image_ref(image))) for image in images]
        return await svc.gateway.chat_complete(
            ChatRequest(
                prompt=prompt,
                images=refs,
                model="muse-chat",
                timeout=svc.settings.chat_timeout,
            )
        )

    async def video(**kwargs):
        return await videos.create_video(VideoCreateRequest(**kwargs), request, svc)

    def join(parts):
        return assemble(story_video.Story(parts=parts), svc)

    job.update(status="queued", error="", stage="Chờ xử lý")
    campaign.save(job)
    task = asyncio.create_task(
        campaign.process(job, analyze, video, lambda k: _lookup(svc, k), join)
    )
    campaign.active[job["id"]] = {"task": task}
    return job


def _ready(svc):
    if campaign.active:
        raise HTTPException(409, "Một dự án đang chạy. Hãy tạm dừng trước khi chuyển.")
    if svc.driver.requires_account and not any(a.is_available() for a in svc.pool.all()):
        raise HTTPException(409, "Chưa có tài khoản sẵn sàng. Kiểm tra mục Accounts.")


@router.post("/campaigns")
async def start_campaign(plan: campaign.Plan, request: Request, svc: Service):
    _ready(svc)
    return _launch(campaign.new_job(plan), request, svc)


@router.get("/campaigns")
async def projects():
    files = sorted(campaign.ROOT.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"id": p.stem, "source": campaign.read(p.stem)["plan"]["urls"][0]} for p in files]


@router.get("/campaigns/{key}")
async def project(key: str):
    job = campaign.read(key)
    if key not in campaign.active and job["status"] in ("queued", "running"):
        job.update(status="paused", stage="Dịch vụ đã khởi động lại. Có thể tiếp tục.")
    return job


@router.post("/campaigns/{key}/pause")
async def pause(key: str):
    if key in campaign.active:
        campaign.active[key]["stop"] = True
    return {"ok": True}


@router.post("/campaigns/{key}/resume")
async def resume(key: str, request: Request, svc: Service, render: bool = False):
    _ready(svc)
    job = campaign.read(key)
    if render:
        job["plan"]["render"] = True
    return _launch(job, request, svc)
