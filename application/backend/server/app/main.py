from fastapi import FastAPI

from app.api.health import router as health_router
from app.modules.video_ingestion.routes import router as video_router

app = FastAPI(
    title="MLOps Platform API",
    description="Shared backend for the MLOps platform.",
    version="0.1.0",
)

app.include_router(health_router)
app.include_router(video_router, prefix="/api/v1")