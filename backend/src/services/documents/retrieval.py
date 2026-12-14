"""Retrieval application logic."""

import json
import re
from sqlalchemy import Engine, text
from backend.src.services.reporting.embeddings import MODEL_VERSION, ReportEmbedder
from backend.src.utils.document_language import document_lexical_terms, response_script, without_fiscal_year

from backend.src.schemas.government_documents import GovernmentAnswer, GovernmentCitation, GovernmentQuestion

from backend.src.repositories.government_documents import (
    retrieve_passages,
)

QUERY_STOP_WORDS = frozenset("""
    what what's is was were are the of in on at by and or a an which how please tell
    me does say about give find show explain for from to do did can could would
    chandigarh government administration document pdf according budget indexed fy fiscal financial year
""".split())


def retrieve_government_passages(
    engine: Engine, question: GovernmentQuestion, embedder: ReportEmbedder | None = None, *, limit: int = 1,
) -> list[GovernmentAnswer]:
    """Rank distinct public PDF pages using full-text and local vector candidates."""
    lexical_question = without_fiscal_year(question.question) if question.financial_year else question.question
    words = re.findall(r"[^\W_]+(?:['’.-][^\W_]+)*", lexical_question.casefold())
    mapped_terms = document_lexical_terms(question.question)
    keywords = mapped_terms or " ".join(
        dict.fromkeys(word for word in words if word not in QUERY_STOP_WORDS)
    )
    if not keywords:
        return []
    variants = [question.question]
    if mapped_terms and response_script(question.question):
        variants.append(mapped_terms)
    vectors = embedder.vectors(variants) if embedder is not None else None
    with engine.connect() as connection:
        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        rows = retrieve_passages(connection, {
            "keywords": keywords, "year": question.financial_year, "model": MODEL_VERSION,
            "source_key": question.source_key, "publisher": question.publisher,
            "source_version": question.source_version, "published_from": question.published_from,
            "published_through": question.published_through,
            "page": question.page,
            "embedding": json.dumps(vectors[0]) if vectors else None,
            "regional_embedding": json.dumps(vectors[1]) if vectors and len(vectors) > 1 else None,
            "allow_corroboration": bool(vectors and not re.search(
                r"\d|\b(?:how many|how much|price|cost|budget|allocated|actual|completed|delivered|no|not|without)\b",
                lexical_question, re.I)),
            "minimum_similarity": 0.72, "limit": min(max(limit, 1), 10),
        }).mappings().all()
    return [
        GovernmentAnswer(
            status="evidence_found",
            method=("semantic" if not row["lexical_match"] else
                    "lexical_with_vector_rerank" if row["used_vector"] else "lexical"),
            answer=" ".join(row["answer"].split()[:22]),
            citations=[GovernmentCitation.model_validate(row)],
        )
        for row in rows
    ]


def search_government_documents(
    engine: Engine, question: GovernmentQuestion, embedder: ReportEmbedder | None = None,
) -> GovernmentAnswer:
    answers = retrieve_government_passages(engine, question, embedder)
    if answers and answers[0].method != "semantic":
        return answers[0]
    # Semantic-only similarity can surface relevant pages for evaluation, but alone does
    # not establish that an excerpt supports a factual answer.
    return GovernmentAnswer(
        status="insufficient_evidence", method="lexical",
        answer="I could not find a passage in the indexed Chandigarh government documents that supports an answer.",
        citations=[],
    )
