from __future__ import annotations

import io
import logging
import threading
from typing import TYPE_CHECKING

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from kotonoha_link.perception.models import PerceptionSnapshot

if TYPE_CHECKING:
    from kotonoha_link.perception.hub import PerceptionHub

logger = logging.getLogger(__name__)


def create_perception_app(hub: PerceptionHub) -> FastAPI:
    app = FastAPI(title="kotonoha-link perception", version="0.1.0")
    settings = hub.settings

    def _check_api_key(authorization: str | None) -> None:
        expected = settings.server.api_key
        if not expected:
            return
        if authorization != f"Bearer {expected}":
            raise HTTPException(status_code=401, detail="Unauthorized")

    @app.post("/v1/perception/frames")
    async def post_frame(
        file: UploadFile = File(...),
        source_id: str = Form("client:remote"),
        analyze: bool = Form(False),
        authorization: str | None = Header(default=None),
    ) -> JSONResponse:
        _check_api_key(authorization)
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Empty image")
        from PIL import Image

        image = Image.open(io.BytesIO(data))
        width, height = image.size
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=85)
        hub.buffer.push(
            buffer.getvalue(),
            width=width,
            height=height,
            source_id=source_id,
        )
        snapshot: PerceptionSnapshot | None = None
        if analyze:
            snapshot = hub.analyze_buffer_frame()
        return JSONResponse(
            {
                "status": "ok",
                "source_id": source_id,
                "snapshot": _snapshot_dict(snapshot) if snapshot else None,
            }
        )

    @app.get("/v1/perception/snapshots/latest")
    def get_latest(authorization: str | None = Header(default=None)) -> JSONResponse:
        _check_api_key(authorization)
        snap = hub.latest_snapshot()
        if snap is None:
            raise HTTPException(status_code=404, detail="No snapshot")
        return JSONResponse(_snapshot_dict(snap))

    @app.post("/v1/perception/analyze")
    def analyze_latest(authorization: str | None = Header(default=None)) -> JSONResponse:
        _check_api_key(authorization)
        try:
            snap = hub.analyze_buffer_frame()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(_snapshot_dict(snap))

    return app


def _snapshot_dict(snap: PerceptionSnapshot) -> dict:
    return {
        "frame_id": snap.frame_id,
        "description": snap.description,
        "captured_at": snap.captured_at.isoformat(),
        "source_id": snap.source_id,
        "model": snap.model,
        "prompt_used": snap.prompt_used,
    }


def run_perception_server(hub: PerceptionHub) -> None:
    import uvicorn

    settings = hub.settings.server
    app = create_perception_app(hub)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


def start_perception_server_thread(hub: PerceptionHub) -> threading.Thread:
    thread = threading.Thread(
        target=run_perception_server,
        args=(hub,),
        daemon=True,
        name="perception-server",
    )
    thread.start()
    return thread
