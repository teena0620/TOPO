from fastapi import APIRouter

from app.api.v1 import (
    endpoints_auth,
    endpoints_compare,
    endpoints_core,
    endpoints_dashboard,
    endpoints_fares,
    endpoints_ingest,
    endpoints_integrations,
    endpoints_map,
    endpoints_metro,
    endpoints_recommendations,
    endpoints_routes,
    ws_alerts,
)

api_v1_router = APIRouter()
api_v1_router.include_router(endpoints_core.router)
api_v1_router.include_router(endpoints_auth.router)
api_v1_router.include_router(endpoints_dashboard.router)
api_v1_router.include_router(endpoints_fares.router)
api_v1_router.include_router(endpoints_compare.router)
api_v1_router.include_router(endpoints_routes.router)
api_v1_router.include_router(endpoints_recommendations.router)
api_v1_router.include_router(endpoints_map.router)
api_v1_router.include_router(endpoints_metro.router)
api_v1_router.include_router(endpoints_ingest.router)
api_v1_router.include_router(endpoints_integrations.router)
api_v1_router.include_router(ws_alerts.router)
