"""Import a reviewed government PDF into the local Chandigarh search index."""

import argparse
import json
import os
from pathlib import Path

from sqlalchemy import create_engine

from backend.src.services.documents.pdf_ingestion import pdf_passages, save_pdf
from backend.src.services.reporting.embeddings import MODEL_VERSION, ReportEmbedder


SOURCES = Path(__file__).resolve().parents[1] / "data/samples/government/sources.json"

def main() -> None:
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=sources, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    args = parser.parse_args()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error("Load DATABASE_URL before importing.")
    source = sources[args.source]
    page_count, passages = pdf_passages(args.pdf, source["sha256"])
    model_path = os.environ.get("REPORT_EMBEDDING_MODEL_PATH", "").strip()
    if model_path:
        embedder = ReportEmbedder(Path(model_path))
        for index in range(0, len(passages), 8):
            batch = passages[index:index + 8]
            vectors = embedder.vectors([item["body"] for item in batch])
            if vectors is None:
                raise RuntimeError("Local embeddings failed. Import was not committed.")
            for item, vector in zip(batch, vectors, strict=True):
                item.update(embedding=json.dumps(vector), embedding_model=MODEL_VERSION)
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            document_id = save_pdf(connection, args.source, source, page_count, passages)
    finally:
        engine.dispose()
    print(json.dumps({
        "document_id": document_id, "source": args.source, "sha256": source["sha256"],
        "pages": page_count, "indexed_pages": len({item["page_number"] for item in passages}),
        "passages": len(passages), "embeddings_requested": bool(model_path),
    }))


if __name__ == "__main__":
    main()
