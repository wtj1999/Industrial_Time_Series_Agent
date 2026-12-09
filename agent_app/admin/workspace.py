"""Mount workspace metrics beside the owner-scoped workspace endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from . import ADMIN_USERNAME
from .metrics import workspace_overview


def workspace_router(require_owner) -> APIRouter:
    router = APIRouter(prefix='/api/workspace/admin', tags=['admin'], dependencies=[Depends(require_owner)])

    @router.get('/overview')
    def overview(request: Request, response: Response, days: int = Query(7, ge=1, le=30)):
        if getattr(request.state, 'workspace_account_username', None) != ADMIN_USERNAME:
            raise HTTPException(403, '仅管理员可访问', headers={'Cache-Control': 'no-store'})
        response.headers['Cache-Control'] = 'no-store'
        with request.app.state.store.connect() as db:
            return workspace_overview(db, days)

    return router
