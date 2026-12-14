"""Document urls application logic."""

import re
from urllib.parse import urlsplit

ARCHIVED_PDF = re.compile(r"/web/[0-9]{14}id_/(https://.+)")


def is_official_pdf_url(url: str) -> bool:
    if any(character.isspace() or ord(character) < 32 for character in url) or "\\" in url:
        return False
    try:
        link = urlsplit(url)
        if link.scheme != "https" or "@" in link.netloc or link.port is not None or link.fragment:
            return False
        if link.hostname == "web.archive.org":
            capture = ARCHIVED_PDF.fullmatch(link.path)
            if capture is None:
                return False
            link = urlsplit(capture[1])
            if "@" in link.netloc or link.port is not None:
                return False
        return bool(link.hostname and link.hostname.endswith((".gov.in", ".nic.in")) and link.path.lower().endswith(".pdf"))
    except ValueError:
        return False
