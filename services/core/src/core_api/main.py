from fastapi import FastAPI

from core_api.allocations.router import router as allocations_router
from core_api.config import get_settings
from core_api.receipts.router import router as receipts_router
from core_api.shared.health.router import router as health_router


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Expense Platform Core API",
        summary="Authoritative API for receipts, allocations, and repayment evidence.",
        version="0.1.0",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
    )
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(allocations_router, prefix="/api/v1")
    application.include_router(receipts_router, prefix="/api/v1")
    return application


app = create_app()
