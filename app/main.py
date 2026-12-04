"""FastAPI application entry point for SMS Survey Engine.

This module initializes the FastAPI application, sets up logging,
registers routers, and handles global exception handling.
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.logging_config import setup_logging, get_logger
from app.middleware.cloudflare_access import CloudflareAccessMiddleware
from app.routes import health, webhook
from app.routes import dashboard
from app.services import slack_notifier

# Initialize logger (will be configured during startup)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager.

    Handles startup and shutdown events for the application.

    Startup:
    - Configure logging
    - Log application startup information
    - Start the Slack sweep loop (if Slack is configured)

    Shutdown:
    - Log shutdown event
    - Clean up resources (if needed)

    Args:
        app: FastAPI application instance

    Yields:
        None
    """
    # Startup
    settings = get_settings()
    setup_logging()

    logger.info(
        f"SMS Survey Engine starting - "
        f"Environment: {settings.environment}, "
        f"Log Level: {settings.log_level}, "
        f"Database: {settings.database_url.split('@')[-1] if '@' in settings.database_url else 'configured'}, "
        f"Version: {settings.git_commit_sha}"
    )

    sweep_task = None
    if slack_notifier.is_enabled():
        sweep_task = asyncio.create_task(slack_notifier.run_sweep_loop())

    yield

    # Shutdown
    if sweep_task is not None:
        sweep_task.cancel()
    logger.info("SMS Survey Engine shutting down")


# Initialize FastAPI application
app = FastAPI(
    title="SMS Survey Engine",
    description="A privacy-first SMS survey engine using Twilio webhooks and PostgreSQL",
    version="1.0.0",
    lifespan=lifespan
)

# Require a valid Cloudflare Access JWT on /dashboard and /api/dashboard.
app.add_middleware(CloudflareAccessMiddleware)


# Root endpoint
@app.get("/")
async def root() -> dict:
    """Root endpoint with basic API information.

    Returns:
        dict: API information and status
    """
    settings = get_settings()
    return {
        "service": "SMS Survey Engine",
        "version": "1.0.0",
        "environment": settings.environment,
        "status": "operational"
    }


# Register routers
app.include_router(health.router, tags=["Health"])
app.include_router(webhook.router, tags=["Webhook"])
app.include_router(dashboard.router)

class SPAStaticFiles(StaticFiles):
    """Static files with a fallback to index.html for client-side routes.

    React Router handles paths such as /dashboard/surveys/x/responses/12 in
    the browser. A direct request for such a path has no matching file, so
    this class returns index.html. Paths with a file extension (for example
    /dashboard/assets/missing.js) still return 404.
    """

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or Path(path).suffix:
                raise
            return await super().get_response("index.html", scope)


# Mount dashboard static files AFTER all router registrations.
_dashboard_dist = Path(__file__).parent.parent / "dashboard" / "dist"
if _dashboard_dist.exists():
    app.mount(
        "/dashboard",
        SPAStaticFiles(directory=str(_dashboard_dist), html=True),
        name="dashboard",
    )


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Global exception handler for unhandled exceptions.

    Logs all unhandled exceptions and returns a generic error response
    to prevent leaking sensitive information.

    Args:
        request: FastAPI request object
        exc: Exception that was raised

    Returns:
        JSONResponse: Generic error response
    """
    logger.error(
        f"Unhandled exception for {request.method} {request.url}: {exc}",
        exc_info=True
    )

    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": "An unexpected error occurred. Please try again later."
        }
    )
