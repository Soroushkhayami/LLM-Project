"""Unified FastAPI application. Model inference stays on the GPU worker."""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api import health, jobs, workers, models, chat
# Re-export for the old standalone Gateway 2 during rollback/migration.
from app.core.security import require_client_auth, require_worker_auth


def create_app(queue_backend=None):
    @asynccontextmanager
    async def lifespan(app):
        if queue_backend is None:
            from app.db import queue
            app.state.queue = queue
        else:
            app.state.queue = queue_backend
        await app.state.queue.init_db()
        yield

    app = FastAPI(title="VAKRA Advanced Unified Inference Gateway",
                  version="0.10.0", lifespan=lifespan)
    for router in (health.router, jobs.router, workers.router, models.router, chat.router):
        app.include_router(router)
    return app


app = create_app()
