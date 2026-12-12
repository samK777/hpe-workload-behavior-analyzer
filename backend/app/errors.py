"""Every error leaves the API in one shape, so a frontend needs one error handler:
  {"error": {"code": "not_found", "message": "what happened, in a sentence", "details": null}}"""
import logging

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .services.containers import DockerError
from .services.remediation import Busy

log = logging.getLogger("uvicorn.error")
CODES = {400: "bad_request", 403: "not_allowed", 404: "not_found", 405: "method_not_allowed", 409: "conflict",
         422: "invalid_input", 503: "not_ready"}


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def _answer(status, code, message, details=None):
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status_code=status)


def _text(e):
    return str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)


def install(app):
    @app.exception_handler(ApiError)
    async def _(_, e):
        return _answer(e.status, e.code, e.message, e.details)

    @app.exception_handler(HTTPException)
    async def _(_, e):
        return _answer(e.status_code, CODES.get(e.status_code, "error"), str(e.detail))

    @app.exception_handler(RequestValidationError)
    async def _(_, e):
        fields = [{"field": ".".join(str(x) for x in d["loc"] if x != "body") or "body", "problem": d["msg"]} for d in e.errors()]
        return _answer(422, "invalid_input", "; ".join(f"{f['field']}: {f['problem']}" for f in fields), fields)

    for kind, status, code in [(PermissionError, 403, "not_allowed"), (KeyError, 404, "not_found"), (ValueError, 400, "bad_request"),
                               (Busy, 409, "conflict"), (DockerError, 503, "docker_unavailable")]:
        def handler(_, e, status=status, code=code):
            return _answer(status, code, _text(e))
        app.add_exception_handler(kind, handler)

    @app.exception_handler(Exception)
    async def _(request, e):
        db = type(e).__module__.split(".")[0] in ("httpx", "postgrest", "storage3", "supabase")
        log.error("%s %s failed", request.method, request.url.path, exc_info=e)
        return _answer(503 if db else 500, "database_unavailable" if db else "internal_error",
                       "the database did not answer" if db else "something went wrong inside the backend; see its log")
