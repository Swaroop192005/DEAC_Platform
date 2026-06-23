"""
DEAC Platform — Router exports
"""

from backend.routers.main import (
    chat_router,
    navigation_router,
    reports_router,
    export_router,
    health_router,
    admin_router,
)

__all__ = [
    "chat_router",
    "navigation_router",
    "reports_router",
    "export_router",
    "health_router",
    "admin_router",
]
