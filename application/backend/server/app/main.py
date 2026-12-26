from fastapi import FastAPI

from app.api.health import router as health_router
from app.modules.video_ingestion.routes import router as video_router

from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="MLOps Platform API",
    description="Shared backend for the MLOps platform.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(video_router, prefix="/api/v1")