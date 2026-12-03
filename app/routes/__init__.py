"""FastAPI route modules package."""

from app.routes.custom_pricing_routes import router as custom_pricing_router
from app.routes.customer_routes import router as customer_router
from app.routes.dashboard_routes import router as dashboard_router
from app.routes.product_routes import router as product_router
from app.routes.quotation_routes import router as quotation_router

__all__ = [
    "custom_pricing_router",
    "customer_router",
    "dashboard_router",
    "product_router",
    "quotation_router",
]
