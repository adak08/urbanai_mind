"""HTTP response dependencies."""

from fastapi import Response


def prevent_caching(response: Response):
    response.headers["Cache-Control"] = "no-store"
