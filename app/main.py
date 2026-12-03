"""FastAPI application entry point and health check endpoints."""

import logging
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.routes import (
    custom_pricing_router,
    customer_router,
    dashboard_router,
    product_router,
    quotation_router,
)

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"

STATIC_DIR.mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "css").mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "js").mkdir(parents=True, exist_ok=True)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(dashboard_router)
app.include_router(customer_router)
app.include_router(product_router)
app.include_router(quotation_router)
app.include_router(custom_pricing_router)


@app.get("/", tags=["System"])
def read_root() -> dict[str, Any]:
    """Basic root endpoint confirming the prototype service is running."""
    return {
        "application": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "health_endpoint": "/health",
    }


@app.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)) -> JSONResponse:
    """Verify application and SQLite database connectivity via SELECT 1."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error("Database health check failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unhealthy",
                "application": settings.app_name,
                "database": "disconnected",
            },
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "healthy",
            "application": settings.app_name,
            "database": "connected",
        },
    )
