"""Dashboard requests share the public API handlers, task store and account pool."""

from fastapi import APIRouter, Depends

from ..deps import require_admin_key
from . import chat, images, videos

router = APIRouter(prefix="/admin/studio", tags=["studio"], dependencies=[Depends(require_admin_key)])
router.add_api_route("/videos", videos.create_video, methods=["POST"])
router.add_api_route("/images", images.generate_images, methods=["POST"])
router.add_api_route("/chat", chat.chat_completions, methods=["POST"], response_model=None)
