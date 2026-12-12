"""Shared PDF extraction and transactional indexing."""

from hashlib import sha256
from pathlib import Path

from sqlalchemy import Connection, text


MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PAGES = 200
WORDS_PER_PASSAGE = 85
OVERLAP_WORDS = 18


def pdf_passages(path: Path, expected_sha256: str) -> tuple[int, list[dict]]:
    with path.open("rb") as stream:
        data = stream.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF snapshot of up to 20 MiB.")
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError("PDF bytes differ from the reviewed source checksum.")

    return extract_pdf(data)


def extract_pdf(data: bytes, *, ocr: bool = False) -> tuple[int, list[dict]]:
    import pymupdf

    if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF snapshot of up to 20 MiB.")
    passages = []
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass or not 1 <= len(document) <= MAX_PAGES:
            raise ValueError("Only unencrypted PDFs with 1–200 pages are supported.")
        for index, page in enumerate(document, start=1):
            blocks = [block[4] for block in page.get_text("blocks", sort=True) if block[6] == 0]
            if ocr and len(" ".join(blocks).strip()) < 25 and page.get_images():
                from backend.city_ingestion_formats import ocr_page

                if index > 20:
                    raise ValueError("OCR uploads support up to 20 pages per snapshot.")
                with pymupdf.open(stream=ocr_page(page), filetype="pdf") as searchable:
                    blocks = [block[4] for block in searchable[0].get_text("blocks", sort=True) if block[6] == 0]
            if sum(map(len, blocks)) > 60_000:
                raise ValueError(f"Page {index} exceeds the supported extraction bounds.")
            number = 0
            for block in blocks:
                words = block.replace("\0", "").replace("\u00ad", "").split()
                if len(words) < 3 or not any(character.isalpha() for character in block):
                    continue
                for start in range(0, len(words), WORDS_PER_PASSAGE - OVERLAP_WORDS):
                    body = " ".join(words[start:start + WORDS_PER_PASSAGE])
                    if len(body) > 12000:
                        raise ValueError(f"Page {index} contains an oversized text passage.")
                    number += 1
                    passages.append({"page_number": index, "passage_number": number, "body": body})
                    if start + WORDS_PER_PASSAGE >= len(words):
                        break
        if not passages:
            raise ValueError("No usable text layer. Review or OCR the source before ingestion.")
        return len(document), passages


def save_pdf(
    connection: Connection, source_key: str, source: dict, page_count: int, passages: list[dict],
) -> int:
    params = {"source_key": source_key, **source, "page_count": page_count}
    connection.execute(text("""
        INSERT INTO government_documents (
            source_key, title, publisher, source_url, overview_url, jurisdiction, source_version,
            financial_year, published_on, sha256, page_count
        ) VALUES (
            :source_key, :title, :publisher, :source_url, :overview_url, :jurisdiction, :source_version,
            :financial_year, CAST(:published_on AS date), :sha256, :page_count
        ) ON CONFLICT (source_key, sha256) DO NOTHING
    """), params)
    document_id = connection.execute(text("""
        SELECT id FROM government_documents WHERE source_key = :source_key AND sha256 = :sha256 FOR UPDATE
    """), params).scalar_one()
    existing = connection.execute(text("""
        SELECT page_number, passage_number, body FROM government_passages
        WHERE document_id = :document_id ORDER BY page_number, passage_number
    """), {"document_id": document_id}).all()
    expected = [(item["page_number"], item["passage_number"], item["body"]) for item in passages]
    if existing and existing != expected:
        raise ValueError("This PDF version already has a different passage layout. Review before reindexing.")
    connection.execute(text("""
        INSERT INTO government_passages (document_id, page_number, passage_number, body, embedding, embedding_model)
        VALUES (:document_id, :page_number, :passage_number, :body, CAST(:embedding AS vector(384)), :embedding_model)
        ON CONFLICT (document_id, page_number, passage_number) DO UPDATE
        SET embedding = EXCLUDED.embedding, embedding_model = EXCLUDED.embedding_model
        WHERE EXCLUDED.embedding IS NOT NULL AND government_passages.body = EXCLUDED.body
          AND government_passages.embedding_model IS DISTINCT FROM EXCLUDED.embedding_model
    """), [
        {"document_id": document_id, "embedding": None, "embedding_model": None, **passage}
        for passage in passages
    ])
    return document_id

