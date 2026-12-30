"""One error shape for the whole API (API Specification section 4)."""

import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger("neo_jarvis")


class ApiError(Exception):
    def __init__(
        self, status_code: int, code: str, message: str, headers: dict | None = None,
        details: dict | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers
        self.details = details


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict | None = None,
    headers: dict | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
                "details": details or {},
            }
        },
        headers={**(headers or {}), "X-Request-ID": request_id or ""},
    )


def register_error_handling(app: FastAPI, allowed_origins: list[str]) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = f"req_{uuid4().hex}"
        # Cross-site request forgery defence: browsers send Origin on state-changing calls.
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            own_origin = f"{request.url.scheme}://{request.url.netloc}"
            if origin != own_origin and origin not in allowed_origins:
                return error_response(request, 403, "origin_not_allowed", "Origin is not allowed.")
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error, request_id=%s", request.state.request_id)
            return error_response(request, 500, "internal_error", "Something went wrong.")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError):
        return error_response(
            request, exc.status_code, exc.code, exc.message, exc.details, exc.headers
        )

    @app.exception_handler(HTTPException)
    async def handle_http_error(request: Request, exc: HTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return error_response(request, exc.status_code, code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        if any(error["type"] == "json_invalid" for error in exc.errors()):
            return error_response(request, 400, "bad_request", "The request body is not valid JSON.")
        # Never echo submitted values back: they may contain a password.
        fields = [
            {"location": ".".join(str(part) for part in e["loc"]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return error_response(
            request, 422, "validation_error", "Some fields are invalid.", {"fields": fields}
        )
