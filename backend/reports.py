"""US04/05/06. Authenticated submission, private list, detail and allowed actions."""
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteError
from starlette.requests import ClientDisconnect

from report_fields import parse_fields
from report_gateway import details, invalid, my_reports, receipt, rpc, summaries, unavailable
from report_photo import MAX_FILE, normalize_photo

MULTIPART = {"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["data"], "properties": {
        "data": {"type": "string", "description": "JSON, see docs/e1/*.request.json"},
        "photo": {"type": "string", "format": "binary"},
    }}}
}}}


class ClueInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    private_clues: str = Field(min_length=1, max_length=1000)


def create_reports_router(access):
    router = access.private_router(prefix="/api/reports", tags=["US04 / US05 / US06"])

    @router.post("", status_code=201, openapi_extra=MULTIPART)
    async def save(request: Request):
        # Bound the entire upload before parsing. Browser FormData supplies Content-Length.
        try:
            size = int(request.headers.get("content-length", ""))
        except ValueError:
            return JSONResponse({"code": "length_required"}, 411)
        if size < 0 or size > MAX_FILE + 65536:
            return JSONResponse({"code": "photo_too_large"}, 413)
        try:
            async with request.form(max_fields=1, max_files=1, max_part_size=32768) as form:
                raw, photo = form.get("data"), form.get("photo")
                if (not isinstance(raw, str) or len(form) != len(form.multi_items())
                        or set(form) - {"data", "photo"} or
                        ("photo" in form and not isinstance(photo, UploadFile))):
                    return invalid({"data": "invalid"})
                data, fields = parse_fields(raw, photo is not None)
                if fields:
                    return invalid(fields)
                params = data.params()
                name = "ll_create_report"
                if photo is not None:
                    body = await photo.read(MAX_FILE + 1)
                    if len(body) > MAX_FILE:
                        return JSONResponse({"code": "photo_too_large"}, 413)
                    try:
                        params["p_photo_base64"] = await run_in_threadpool(
                            normalize_photo, body, photo.content_type
                        )
                    except ValueError:
                        return invalid({"photo": "invalid_photo"})
                    name = "ll_create_with_photo"
        except (ClientDisconnect, OSError, ValueError, StarletteError):
            return JSONResponse({"code": "upload_failed"}, 400)
        result = await run_in_threadpool(rpc, access, request, name, params)
        return receipt(result, data)

    @router.get("")
    def list_mine(request: Request):
        # Only the verified session selects the account. No client filter is forwarded.
        return my_reports(rpc(access, request, "ll_my_reports", {}))

    @router.get("/{report_id}")
    def read(report_id: UUID, request: Request):
        result = rpc(access, request, "ll_report_details", {"p_report_id": str(report_id)})
        return details(result, report_id)

    @router.get("/{loss_id}/found-summaries")
    def read_summaries(loss_id: UUID, request: Request):
        """Approved finds for the signed-in caller's own active loss."""
        result = rpc(access, request, "ll_found_summaries", {"p_loss_id": str(loss_id)})
        return summaries(result, loss_id)

    @router.post("/{report_id}/clues")
    def complete(report_id: UUID, data: ClueInput, request: Request):
        result = rpc(access, request, "ll_add_clues",
                     {"p_report_id": str(report_id), "p_private_clues": data.private_clues})
        if isinstance(result, JSONResponse):
            return result
        if result is None:
            raise HTTPException(404)
        if result.get("report_id") != str(report_id) or result.get("needs_more_clues") is not False:
            return unavailable()
        return {"report_id": str(report_id), "needs_more_clues": False}

    return router
