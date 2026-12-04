"""PATCHPILOT FastAPI application."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# Load a local .env when running outside Render. Render injects environment
# variables directly, so this is harmless there and keeps local setup simple.
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# CORS origins — only allow the frontend dev server and production build
ALLOWED_ORIGINS = os.environ.get(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173",
).split(",")
ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in ALLOWED_ORIGINS if origin.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("PATCHPILOT API starting up...")
    try:
        from .services import repository as repo_svc
        repo_svc.load_demo_repository()
        logger.info("Demo repository loaded successfully")
    except Exception as e:
        logger.warning(f"Could not pre-load demo repository: {e}")
    yield
    # Shutdown
    logger.info("PATCHPILOT API shutting down.")


app = FastAPI(
    title="PATCHPILOT API",
    description="Intelligent codebase dependency and change impact analysis",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Accept"],
)

app.include_router(router, prefix="/api")


@app.get("/", include_in_schema=False)
async def root():
    """Return a friendly landing response for the deployed API service."""
    return {
        "name": "PATCHPILOT API",
        "status": "ok",
        "health": "/api/health",
        "docs": "/docs",
    }
