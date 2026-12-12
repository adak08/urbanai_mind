"""Read-only retrieval from the indexed, public Chandigarh PDF corpus."""

import json
import re
from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.report_embeddings import MODEL_VERSION, ReportEmbedder
from backend.document_language import document_lexical_terms, response_script, without_fiscal_year


QUERY_STOP_WORDS = frozenset("""
    what what's is was were are the of in on at by and or a an which how please tell
    me does say about give find show explain for from to do did can could would
    chandigarh government administration document pdf according budget indexed fy fiscal financial year
""".split())


QuestionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
SourceKey = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,99}$")]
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


class GovernmentFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    financial_year: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")] | None = None
    source_key: SourceKey | None = None
    publisher: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    source_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None


class GovernmentQuestion(GovernmentFilters):
    question: QuestionText
    published_from: date | None = None
    published_through: date | None = None
    page: Annotated[int, Field(ge=1, le=2000)] | None = None


class GovernmentDocument(BaseModel):
    source_key: str
    title: str
    publisher: str
    version: str
    financial_year: str | None
    published_on: date | None
    url: str
    page_count: int
    indexed_pages: int


class GovernmentCitation(BaseModel):
    title: str
    publisher: str
    jurisdiction: Literal["IN-CH"]
    version: str
    financial_year: str | None
    published_on: date | None
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    page: Annotated[int, Field(gt=0)]
    url: str


class GovernmentAnswer(BaseModel):
    status: Literal["evidence_found", "insufficient_evidence"]
    method: Literal["lexical", "lexical_with_vector_rerank", "semantic"]
    answer: str
    citations: list[GovernmentCitation]


RETRIEVE_PASSAGE = text("""
    WITH request AS (
        SELECT plainto_tsquery('english', :keywords) AS terms,
               tsvector_to_array(to_tsvector('english', :keywords)) AS lexemes,
               CAST(:embedding AS vector(384)) AS query_vector,
               CAST(:regional_embedding AS vector(384)) AS regional_vector,
               CAST(:year AS text) AS year,
               CAST(:source_key AS text) AS source_key,
               CAST(:publisher AS text) AS publisher,
               CAST(:source_version AS text) AS version,
               CAST(:published_from AS date) AS published_from,
               CAST(:published_through AS date) AS published_through
    ), matches AS (
        SELECT document.id, document.title, document.publisher, document.jurisdiction,
               document.source_version AS version, document.financial_year, document.published_on,
               document.sha256, document.source_url, passage.page_number AS page, passage.passage_number,
               passage.body, request.terms, ts_rank_cd(passage.searchable, request.terms) AS lexical_rank,
               CASE WHEN :allow_corroboration AND cardinality(request.lexemes) >= 4 THEN (
                   SELECT count(*) FROM unnest(request.lexemes) AS lexeme
                   WHERE lexeme = ANY(tsvector_to_array(passage.searchable))
               ) >= greatest(3, cardinality(request.lexemes) - 1) ELSE false END AS lexical_overlap,
               CASE WHEN passage.embedding_model = :model AND request.query_vector IS NOT NULL
                    THEN greatest(0, 1 - (passage.embedding <=> request.query_vector),
                                  1 - (passage.embedding <=> request.regional_vector))
               END AS semantic_rank
        FROM government_documents AS document
        JOIN government_passages AS passage ON passage.document_id = document.id
        CROSS JOIN request
        WHERE document.jurisdiction = 'IN-CH'
          AND NOT EXISTS (
              SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key = document.source_key
          )
          AND passage.page_number <= document.page_count
          AND (CAST(:page AS integer) IS NULL OR passage.page_number = :page)
          AND (request.year IS NULL OR document.financial_year = request.year)
          AND (request.source_key IS NULL OR document.source_key = request.source_key)
          AND (request.publisher IS NULL OR lower(document.publisher) = lower(request.publisher))
          AND (request.version IS NULL OR document.source_version = request.version)
          AND (request.published_from IS NULL OR document.published_on >= request.published_from)
          AND (request.published_through IS NULL OR document.published_on <= request.published_through)
          AND (request.version IS NOT NULL OR NOT EXISTS (
              SELECT 1 FROM government_documents AS newer
              WHERE newer.source_key = document.source_key AND newer.id > document.id
                AND (request.year IS NULL OR newer.financial_year = request.year)
                AND (request.published_from IS NULL OR newer.published_on >= request.published_from)
                AND (request.published_through IS NULL OR newer.published_on <= request.published_through)
          ))
          AND (passage.searchable @@ request.terms OR
               (request.query_vector IS NOT NULL AND passage.embedding_model = :model))
    ), supported AS (
        SELECT *, lexical_overlap AND coalesce(semantic_rank >= 0.78, false) AS corroborated
        FROM matches
    ), ranked AS (
        SELECT *, row_number() OVER (PARTITION BY id, page
            ORDER BY (lexical_rank > 0) DESC, corroborated DESC, lexical_rank + 0.15 * coalesce(semantic_rank, 0) DESC,
                     passage_number) AS page_rank
        FROM supported WHERE lexical_rank > 0 OR semantic_rank >= :minimum_similarity
    )
    SELECT title, publisher, jurisdiction, version, financial_year, published_on, sha256, page,
           source_url || '#page=' || page AS url,
           CASE WHEN lexical_rank = 0 OR cardinality(string_to_array(body, ' ')) <= 22 THEN body
                ELSE ts_headline('english', body, terms,
                    'StartSel="", StopSel="", MaxWords=22, MinWords=20, MaxFragments=1')
           END AS answer,
           semantic_rank IS NOT NULL AS used_vector, lexical_rank > 0 OR corroborated AS lexical_match
    FROM ranked WHERE page_rank = 1
    ORDER BY (lexical_rank > 0) DESC, corroborated DESC, lexical_rank + 0.15 * coalesce(semantic_rank, 0) DESC, id, page, passage_number
    LIMIT :limit
""")

LIST_DOCUMENTS = text("""
    WITH current_documents AS (
        SELECT DISTINCT ON (source_key) id, source_key, title, publisher, source_version,
               financial_year, published_on, source_url, page_count
        FROM government_documents
        WHERE jurisdiction = 'IN-CH'
        ORDER BY source_key, id DESC
    )
    SELECT document.source_key, document.title, document.publisher, document.source_version AS version,
           document.financial_year, document.published_on, document.source_url AS url, document.page_count,
           pages.indexed_pages
    FROM current_documents AS document
    JOIN LATERAL (
        SELECT count(DISTINCT page_number) AS indexed_pages
        FROM government_passages WHERE document_id = document.id
    ) AS pages ON pages.indexed_pages > 0
    WHERE NOT EXISTS (
        SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key = document.source_key
    )
    ORDER BY document.title, document.source_key
""")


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
        rows = connection.execute(RETRIEVE_PASSAGE, {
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


def create_government_router(engine: Engine, embedder: ReportEmbedder | None = None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/IN-CH/government/documents", response_model=list[GovernmentDocument])
    def list_government_documents():
        try:
            with engine.connect() as connection:
                return connection.execute(LIST_DOCUMENTS).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Government document index unavailable") from None

    @router.post("/api/cities/IN-CH/government/ask", response_model=GovernmentAnswer)
    def ask_government(question: GovernmentQuestion):
        try:
            return search_government_documents(engine, question, embedder)
        except SQLAlchemyError:
            raise HTTPException(503, "Government document search unavailable") from None

    return router
