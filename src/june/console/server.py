"""HTTP + WebSocket console for live graph execution."""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from june.channels import ChatService
from june.config import JuneSettings
from june.console.hub import ConsoleHub, ConsoleSnapshot
from june.orchestrator import Orchestrator
from june.providers.junespark import JunesparkProvider

try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles
except ImportError:  # pragma: no cover - optional extra
    FastAPI = None  # type: ignore[misc, assignment]
    WebSocket = None  # type: ignore[misc, assignment]
    WebSocketDisconnect = Exception  # type: ignore[misc, assignment]
    FileResponse = None  # type: ignore[misc, assignment]
    JSONResponse = None  # type: ignore[misc, assignment]
    StaticFiles = None  # type: ignore[misc, assignment]


def create_app(
    hub: ConsoleHub,
    *,
    orchestrator: Orchestrator | None = None,
    provider: JunesparkProvider | None = None,
    chat_service: ChatService | None = None,
    settings: JuneSettings | None = None,
) -> Any:
    if FastAPI is None or WebSocket is None:
        raise RuntimeError(
            "Web console requires the console extra: pip install 'june[console]'"
        )

    from unchartable.skin_pack import export_skin_library

    # Export via the dependency's public API: artwork, modules and fonts always
    # come from the same installed distribution, including in a built June wheel.
    library = TemporaryDirectory(prefix="june-unchartable-")
    try:
        library_root = export_skin_library(Path(library.name) / "library")
    except Exception:
        library.cleanup()
        raise

    @asynccontextmanager
    async def lifespan(app: Any) -> AsyncIterator[None]:
        if not library_root.exists():
            export_skin_library(library_root)
        try:
            yield
        finally:
            shutil.rmtree(library_root)

    app = FastAPI(title="June Console", version="0.1.0", lifespan=lifespan)
    app.state.skin_library = library
    app.mount(
        "/unchartable", StaticFiles(directory=str(library_root)), name="unchartable"
    )
    static_root = _static_directory()
    if static_root.is_dir() and StaticFiles is not None:
        app.mount("/static", StaticFiles(directory=str(static_root)), name="static")

    if (
        orchestrator is not None
        and provider is not None
        and chat_service is not None
        and settings is not None
    ):
        from june.console.chat_api import mount_chat_routes

        mount_chat_routes(
            app,
            settings=settings,
            orchestrator=orchestrator,
            provider=provider,
            chat_service=chat_service,
            hub=hub,
        )

    @app.get("/")
    async def index() -> Any:
        return FileResponse(static_root / "index.html")

    @app.get("/creator")
    async def creator() -> Any:
        """Agent creator preview — flowchart authoring + Unchartable skin gallery."""
        return FileResponse(static_root / "creator.html")

    @app.get("/api/snapshot")
    async def api_snapshot() -> Any:
        return JSONResponse(hub.snapshot().to_dict())

    @app.get("/api/status")
    async def api_status() -> Any:
        snap = hub.snapshot()
        return JSONResponse(
            {
                "status": snap.status,
                "run_id": snap.run_id,
                "orchestrator": snap.orchestrator,
            }
        )

    @app.post("/api/scene")
    async def api_select_scene(body: dict[str, Any]) -> Any:
        from june.console.scene import ROOT_SCENE_ID

        node_id = body.get("node_id")
        if node_id in (None, "", "root", ROOT_SCENE_ID):
            hub.select_node(ROOT_SCENE_ID)
        else:
            hub.select_node(str(node_id))
        return JSONResponse(hub.snapshot().to_dict())

    @app.get("/api/instance/{run_id}/world")
    async def api_instance_world(run_id: str) -> Any:
        world = hub.instance_world(run_id)
        if world is None:
            return JSONResponse({"error": "instance not found", "run_id": run_id}, status_code=404)
        pipeline_nodes = hub.instance_pipeline_nodes(run_id) or {}
        return JSONResponse(
            {"run_id": run_id, "world": world, "pipeline_nodes": pipeline_nodes}
        )

    @app.get("/api/instance/{run_id}/node/{node_id:path}")
    async def api_instance_node(run_id: str, node_id: str) -> Any:
        detail = hub.instance_node_detail(run_id, node_id)
        if detail is None:
            return JSONResponse(
                {"error": "node not found", "run_id": run_id, "node_id": node_id},
                status_code=404,
            )
        return JSONResponse(detail)

    @app.websocket("/ws")
    async def ws_console(websocket: WebSocket) -> None:
        await websocket.accept()
        queue: asyncio.Queue[ConsoleSnapshot] = asyncio.Queue(maxsize=32)
        loop = asyncio.get_running_loop()

        def _enqueue(snap: ConsoleSnapshot) -> None:
            try:
                queue.put_nowait(snap)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(snap)
                except asyncio.QueueFull:
                    pass

        def push(snap: ConsoleSnapshot) -> None:
            # Hub updates arrive from cron/chat worker threads; marshal onto the
            # event loop so asyncio.Queue stays correct.
            loop.call_soon_threadsafe(_enqueue, snap)

        hub.subscribe(push)
        try:
            await websocket.send_json(hub.snapshot().to_dict())
            while True:
                snap = await queue.get()
                await websocket.send_json(snap.to_dict())
        except WebSocketDisconnect:
            return

    return app


def _static_directory() -> Path:
    try:
        ref = resources.files("june.console") / "static"
        with resources.as_file(ref) as path:
            return Path(path)
    except (ModuleNotFoundError, FileNotFoundError):
        return Path(__file__).resolve().parent / "static"


async def serve_console(
    hub: ConsoleHub,
    *,
    host: str = "0.0.0.0",
    port: int = 8080,
    orchestrator: Orchestrator | None = None,
    provider: JunesparkProvider | None = None,
    chat_service: ChatService | None = None,
    settings: JuneSettings | None = None,
) -> None:
    import uvicorn

    app = create_app(
        hub,
        orchestrator=orchestrator,
        provider=provider,
        chat_service=chat_service,
        settings=settings,
    )
    config = uvicorn.Config(app, host=host, port=port, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()


async def snapshot_stream(hub: ConsoleHub) -> AsyncIterator[ConsoleSnapshot]:
    """Async iterator over hub updates (for tests)."""
    queue: asyncio.Queue[ConsoleSnapshot] = asyncio.Queue()

    def push(snap: ConsoleSnapshot) -> None:
        queue.put_nowait(snap)

    hub.subscribe(push)
    yield hub.snapshot()
    while True:
        yield await queue.get()
