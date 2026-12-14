"""Compare keyword-only and hybrid ranking against previously reviewed PDF pages."""

import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy import create_engine

from backend.src.utils.document_language import response_script
from backend.src.schemas.government_documents import GovernmentQuestion
from backend.src.services.documents.retrieval import retrieve_government_passages
from backend.src.services.reporting.embeddings import ReportEmbedder


def evaluate(engine, examples, embedder) -> dict:
    recall, precision, top_one, abstain, durations = [], [], [], [], []
    by_language = {}
    for example in examples:
        expected = set(example["pages"])
        question = GovernmentQuestion.model_validate({key: value for key, value in example.items() if key != "pages"})
        start = perf_counter()
        ranked = retrieve_government_passages(engine, question, embedder, limit=5)
        durations.append((perf_counter() - start) * 1000)
        language = response_script(question.question) or "English"
        language_counts = by_language.setdefault(language, {"answerable": 0, "correct_top_page": 0,
                                                             "unanswerable": 0, "correct_abstentions": 0})
        if expected:
            pages = {entry.citations[0].page for entry in ranked}
            recall.append(len(expected & pages) / len(expected))
            precision.append(len(expected & pages) / 5)
            served = bool(ranked and ranked[0].method != "semantic" and ranked[0].citations[0].page in expected)
            top_one.append(served)
            language_counts["answerable"] += 1
            language_counts["correct_top_page"] += served
        else:
            declined = not ranked or ranked[0].method == "semantic"
            abstain.append(declined)
            language_counts["unanswerable"] += 1
            language_counts["correct_abstentions"] += declined
    return {
        "examples": len(examples), "recall_at_5": sum(recall) / len(recall),
        "precision_at_5": sum(precision) / len(precision), "correct_page_at_1": sum(top_one) / len(top_one),
        "correct_abstention": sum(abstain) / len(abstain), "median_retrieval_ms": round(median(durations), 1),
        "by_language": by_language,
    }


def main() -> None:
    corpus = Path(__file__).resolve().parents[1] / "data/samples/government/retrieval-evaluation.json"
    examples = json.loads(corpus.read_text(encoding="utf-8"))
    embedder = ReportEmbedder(Path(os.environ["REPORT_EMBEDDING_MODEL_PATH"]))
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    try:
        print(json.dumps({"keyword_only": evaluate(engine, examples, None),
                          "hybrid": evaluate(engine, examples, embedder)}, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
