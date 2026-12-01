from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.db import create_tables
from backend.routers.companies import router as companies_router
from backend.routers.crawls import router as crawls_router
from backend.routers.analysis import router as analysis_router
from backend.routers.health import router as health_router
from backend.routers.interview import router as interview_router
from backend.routers.sources import router as sources_router
from backend.routers.operations import router as operations_router
from backend.services.scheduler import configure_scheduler, shutdown_scheduler


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    create_tables()
    configure_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(title="Signal Stack API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health_router)
app.include_router(companies_router)
app.include_router(interview_router)
app.include_router(sources_router)
app.include_router(crawls_router)
app.include_router(analysis_router)
app.include_router(operations_router)
