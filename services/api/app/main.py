"""HumanTwin AI API: FastAPI modular monolith (docs/plan/04_ARCHITECTURE_AND_REPO.md)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.assistant.router import router as quick_add_router
from app.auth.router import router as auth_router
from app.catalogue.router import router as catalogue_router
from app.common.errors import install_error_handlers
from app.common.logging import configure_logging, install_request_middleware
from app.core.config import get_settings
from app.db.session import dispose_engine
from app.health.router import router as health_router
from app.jobs.router import router as jobs_router
from app.kg.bridge import get_kg
from app.meals.photo import router as photo_router
from app.meals.router import router as meals_router
from app.nutrition.router import router as foods_router
from app.profile.router import router as profile_router
from app.progress.router import router as progress_router
from app.recommend.feedback import router as feedback_router
from app.recommend.router import router as recommend_router
from app.records.daily import router as daily_router
from app.records.health_import import router as health_import_router
from app.records.medications import router as medications_router
from app.review.router import router as review_router
from app.sharing.account import router as dietitian_router
from app.sharing.router import router as sharing_router
from app.twin.router import router as twin_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await asyncio.to_thread(get_kg)  # open the graph once, read-only
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="HumanTwin AI API",
        version=__version__,
        description="Versioned digital twin, safety-gated meal recommendations and body simulation.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    install_request_middleware(app)
    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(medications_router)
    app.include_router(daily_router)
    app.include_router(health_import_router)
    app.include_router(quick_add_router)
    app.include_router(progress_router)
    app.include_router(foods_router)
    app.include_router(meals_router)
    app.include_router(photo_router)
    app.include_router(catalogue_router)
    app.include_router(twin_router)
    app.include_router(recommend_router)
    app.include_router(feedback_router)
    app.include_router(dietitian_router)
    app.include_router(sharing_router)
    app.include_router(review_router)
    app.include_router(jobs_router)
    return app


app = create_app()
