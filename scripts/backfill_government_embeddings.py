"""Resume local ONNX embedding of indexed public Chandigarh PDF passages."""

import argparse
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, text

from backend.src.services.reporting.embeddings import MODEL_VERSION, ReportEmbedder


ELIGIBLE = """
    FROM government_passages AS passage
    JOIN government_documents AS document ON document.id = passage.document_id
    WHERE document.jurisdiction = 'IN-CH'
      AND passage.embedding_model IS DISTINCT FROM :model
      AND NOT EXISTS (
          SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key = document.source_key
      )
"""
NEXT_BATCH = text("""
    SELECT passage.document_id, passage.page_number, passage.passage_number, passage.body
""" + ELIGIBLE + """
    ORDER BY passage.document_id, passage.page_number, passage.passage_number
    LIMIT :batch_size
""")
REMAINING = text("SELECT count(*) " + ELIGIBLE)
SAVE_EMBEDDING = text("""
    UPDATE government_passages AS passage
    SET embedding = CAST(:embedding AS vector(384)), embedding_model = :model
    FROM government_documents AS document
    WHERE passage.document_id = :document_id AND passage.page_number = :page_number
      AND passage.passage_number = :passage_number AND passage.body = :body
      AND passage.embedding_model IS DISTINCT FROM :model
      AND document.id = passage.document_id
      AND NOT EXISTS (
          SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key = document.source_key
      )
""")


def backfill(engine, embedder: ReportEmbedder, batch_size: int, max_batches: int | None = None) -> dict:
    updated, failed, completed = 0, 0, 0
    while max_batches is None or completed < max_batches:
        with engine.connect() as connection:
            rows = connection.execute(NEXT_BATCH, {"model": MODEL_VERSION, "batch_size": batch_size}).mappings().all()
        if not rows:
            break
        vectors = embedder.vectors([row["body"] for row in rows])
        if vectors is None or len(vectors) != len(rows):
            failed = len(rows)
            break
        with engine.begin() as connection:
            for row, vector in zip(rows, vectors, strict=True):
                updated += connection.execute(SAVE_EMBEDDING, {
                    **row, "model": MODEL_VERSION, "embedding": json.dumps(vector, allow_nan=False),
                }).rowcount
        completed += 1
    with engine.connect() as connection:
        remaining = connection.execute(REMAINING, {"model": MODEL_VERSION}).scalar_one()
    return {"model": MODEL_VERSION, "updated": updated, "failed": failed, "remaining": remaining}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=16, choices=range(1, 65), metavar="1-64")
    parser.add_argument("--max-batches", type=int)
    args = parser.parse_args()
    database_url, model_path = os.getenv("DATABASE_URL"), os.getenv("REPORT_EMBEDDING_MODEL_PATH")
    if not database_url or not model_path:
        parser.error("Load DATABASE_URL and REPORT_EMBEDDING_MODEL_PATH first.")
    if args.max_batches is not None and args.max_batches < 1:
        parser.error("--max-batches must be positive.")
    embedder = ReportEmbedder(Path(model_path))
    engine = create_engine(database_url, connect_args={"timeout": 3})
    try:
        result = backfill(engine, embedder, args.batch_size, args.max_batches)
    finally:
        engine.dispose()
    print(json.dumps(result), flush=True)
    if result["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
