"""FastAPI 应用入口。生产模式下同时托管前端构建产物（frontend/dist）。"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router
from .config import FRONTEND_DIST, get_settings
from .db.session import ensure_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="ReqTestAI", version="0.1.0", lifespan=lifespan,
                  description="基于大语言模型的需求理解与自动化测试用例生成工具")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
        allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"],
    )
    app.include_router(router)

    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            file = FRONTEND_DIST / path
            if path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
                return FileResponse(file)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
