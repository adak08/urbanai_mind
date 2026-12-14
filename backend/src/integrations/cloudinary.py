"""Private receipt and delivery of normalized report photos through Cloudinary."""

import os
import re
from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPException as HTTPTransportError
from io import BytesIO
from time import time
from urllib.request import urlopen
from uuid import UUID

from cloudinary.exceptions import Error as CloudinaryError
from cloudinary.uploader import upload
from cloudinary.utils import private_download_url
from fastapi import HTTPException
from urllib3.exceptions import HTTPError as CloudinaryTransportError

from backend.src.services.storage.photos import MAX_NORMALIZED_PHOTO_BYTES


@dataclass(frozen=True)
class CloudinaryPhotos:
    cloud_name: str
    api_key: str = field(repr=False)
    api_secret: str = field(repr=False)

    def options(self) -> dict:
        return {
            "cloud_name": self.cloud_name,
            "api_key": self.api_key,
            "api_secret": self.api_secret,
            "resource_type": "image",
            "type": "authenticated",
            "secure": True,
        }

    def store(self, account_id: UUID, submission_id: UUID, request_digest: str, content: bytes) -> str:
        # A retry after a lost response can reuse the same authenticated object without overwriting it.
        identity = sha256(f"{account_id}:{submission_id}:{request_digest}".encode("ascii")).hexdigest()
        public_id = f"urbanmind-report-{identity}"
        try:
            result = upload(BytesIO(content), public_id=public_id, overwrite=False, timeout=8, **self.options())
        except (CloudinaryError, CloudinaryTransportError, OSError):
            raise HTTPException(status_code=503, detail="Private photo storage is temporarily unavailable") from None
        if result.get("existing") is True and result.get("public_id", public_id) == public_id:
            self.read(public_id, sha256(content).hexdigest())
            return public_id
        if (
            result.get("public_id") != public_id
            or result.get("type") != "authenticated"
            or result.get("resource_type") != "image"
            or result.get("format") != "jpg"
        ):
            raise HTTPException(status_code=503, detail="Private photo storage returned an unexpected asset")
        return public_id

    def read(self, public_id: str, digest: str) -> bytes:
        try:
            url = private_download_url(public_id, "jpg", expires_at=int(time()) + 60, **self.options())
            with urlopen(url, timeout=4) as response:
                data = response.read(MAX_NORMALIZED_PHOTO_BYTES + 1)
        except (CloudinaryError, OSError, HTTPTransportError):
            raise HTTPException(status_code=503, detail="Private photo storage is temporarily unavailable") from None
        if not data or len(data) > MAX_NORMALIZED_PHOTO_BYTES or sha256(data).hexdigest() != digest:
            raise HTTPException(status_code=503, detail="Private photo integrity check failed")
        return data


def load_cloudinary_photos() -> CloudinaryPhotos | None:
    cloud_name = os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.environ.get("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.environ.get("CLOUDINARY_API_SECRET", "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]+", cloud_name) and api_key and api_secret:
        return CloudinaryPhotos(cloud_name, api_key, api_secret)
    return None
