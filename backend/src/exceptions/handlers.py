"""Shared HTTP error responses."""

from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError


async def validation_error(request, error):
    if request.url.path.startswith("/api/account"):
        return JSONResponse({"detail": "Check the submitted information."}, status_code=422)
    return await request_validation_exception_handler(request, error)


async def database_unavailable(_request, _error):
    return JSONResponse({"detail": "Database temporarily unavailable"}, status_code=503)


def install_exception_handlers(app):
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(SQLAlchemyError, database_unavailable)
