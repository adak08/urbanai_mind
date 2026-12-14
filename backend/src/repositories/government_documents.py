"""Government documents application logic."""

from sqlalchemy import text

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


def insert_document(connection, params):
    return connection.execute(text("""
        INSERT INTO government_documents (
            source_key, title, publisher, source_url, overview_url, jurisdiction, source_version,
            financial_year, published_on, sha256, page_count
        ) VALUES (
            :source_key, :title, :publisher, :source_url, :overview_url, :jurisdiction, :source_version,
            :financial_year, CAST(:published_on AS date), :sha256, :page_count
        ) ON CONFLICT (source_key, sha256) DO NOTHING
    """), params)


def lock_document_for_index(connection, params):
    return connection.execute(text("""
        SELECT id FROM government_documents WHERE source_key = :source_key AND sha256 = :sha256 FOR UPDATE
    """), params)


def stored_passages(connection, params):
    return connection.execute(text("""
        SELECT page_number, passage_number, body FROM government_passages
        WHERE document_id = :document_id ORDER BY page_number, passage_number
    """), params)


def insert_passages(connection, params):
    return connection.execute(text("""
        INSERT INTO government_passages (document_id, page_number, passage_number, body, embedding, embedding_model)
        VALUES (:document_id, :page_number, :passage_number, :body, CAST(:embedding AS vector(384)), :embedding_model)
        ON CONFLICT (document_id, page_number, passage_number) DO UPDATE
        SET embedding = EXCLUDED.embedding, embedding_model = EXCLUDED.embedding_model
        WHERE EXCLUDED.embedding IS NOT NULL AND government_passages.body = EXCLUDED.body
          AND government_passages.embedding_model IS DISTINCT FROM EXCLUDED.embedding_model
    """), params)


def retrieve_passages(connection, params):
    return connection.execute(RETRIEVE_PASSAGE, params)


def list_available_documents(connection):
    return connection.execute(LIST_DOCUMENTS)
