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


KNOWN = [(PermissionError, 403, "not_allowed"), (KeyError, 404, "not_found"), (ValueError, 400, "bad_request"), (Busy, 409, "conflict"),
         (DockerError, 503, "docker_unavailable")]
DATABASE = ("httpx", "httpcore", "postgrest", "storage3", "supabase")


def describe(e):
    """(status, code, message, details) of any error, in words a person can act on. What is not expected goes to the log, not to the person"""
    if isinstance(e, ApiError):
        return e.status, e.code, e.message, e.details
    if type(e).__module__.split(".")[0] in DATABASE:
        log.error("the database did not answer: %s", e)
        return 503, "database_unavailable", "The database did not answer. Check the internet connection and try again", None
    # raised on purpose by our own code, unlike a JSON, Unicode or file error from deep inside
    ours = type(e) in (KeyError, ValueError, PermissionError, Busy, DockerError) and getattr(e, "errno", None) is None
    for kind, status, code in KNOWN:
        if ours and isinstance(e, kind):
            return status, code, _text(e), {"reason": e.reason} if isinstance(e, DockerError) else None
    log.error("unexpected error", exc_info=e)
    return 500, "internal_error", "Something went wrong inside the program. Try again. If it keeps happening, the window it was started in shows the details", None


def install(app):
    @app.exception_handler(ApiError)
    async def _(_, e):
        return _answer(*describe(e))

    @app.exception_handler(HTTPException)
    async def _(_, e):
        return _answer(e.status_code, CODES.get(e.status_code, "error"), str(e.detail))

    @app.exception_handler(RequestValidationError)
    async def _(_, e):
        fields = [{"field": ".".join(str(x) for x in d["loc"] if x != "body") or "body", "problem": d["msg"]} for d in e.errors()]
        return _answer(422, "invalid_input", "; ".join(f"{f['field']}: {f['problem']}" for f in fields), fields)

    async def handler(_, e):
        return _answer(*describe(e))
    for kind in [k for k, _, _ in KNOWN] + [Exception]:
        app.add_exception_handler(kind, handler)
