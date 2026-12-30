"""US08 / J08. Read category explanations separately from Sprint 1 summaries."""
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from matching_reasons import reason_response
from report_gateway import rpc
from session_access import error


def unavailable():
    return JSONResponse({"code": "match_reasons_unavailable"}, 502)


def create_match_reasons_router(access):
    router = access.private_router(prefix="/api/reports", tags=["US08"])

    @router.get("/{loss_id}/match-reasons")
    def read_reasons(loss_id: UUID, request: Request):
        """Use the session token for one fresh, version-checked read per request."""
        handle = request.cookies.get("ll_session")
        session = access.store.get(handle)
        if session is None:
            return error(401)
        result = rpc(access, request, "ll_match_reasons", {"p_loss_id": str(loss_id)})
        # A logout or session rotation can happen while the RPC is in flight.
        if access.store.get(handle) is not session:
            return error(401)
        if isinstance(result, JSONResponse):
            return result if result.status_code in (401, 429) else unavailable()
        if result is None:
            raise HTTPException(404)
        try:
            return reason_response(result, loss_id)
        except ValueError:
            return unavailable()

    return router
