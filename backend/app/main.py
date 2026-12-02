import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langchain_core.language_models import BaseChatModel

from app.agent.graph import build_graph
from app.agent.llm import chat_model, fallback_model, judge_model
from app.agent.memory import agent_memory
from app.agent.tracing import flush_langfuse, sync_langfuse_prices
from app.api import admin_routes, auth_routes, chat_routes, desk_routes
from app.settings import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(model: BaseChatModel | None = None, judge: BaseChatModel | None = None,
               fallback: BaseChatModel | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.seed_if_empty:
            from scripts.seed import seed_if_empty

            seed_if_empty()
        threading.Thread(target=sync_langfuse_prices, daemon=True).start()   # never delays startup
        async with agent_memory() as memory:
            main_model = model or chat_model()
            backup = fallback if model else fallback_model()
            app.state.graph = build_graph(main_model, memory, fallback=backup)
            app.state.judge = judge or (judge_model() if settings.grounding_check else None)
            yield
        flush_langfuse()

    app = FastAPI(title="Shopnest customer support", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def only_through_cdn(request: Request, call_next):
        # /api/health stays open: Lambda's adapter calls it directly to know the app has started.
        blocked = request.headers.get("x-origin-verify") != settings.origin_secret
        if settings.origin_secret and blocked and request.url.path != "/api/health":
            return JSONResponse({"detail": "Not found."}, status_code=404)
        return await call_next(request)

    for router in (auth_routes.router, chat_routes.router, desk_routes.router, admin_routes.router):
        app.include_router(router)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
