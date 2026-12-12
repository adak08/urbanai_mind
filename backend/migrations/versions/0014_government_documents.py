"""Store versioned, page-cited government PDF passages."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE government_documents (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_key text NOT NULL,
            title text NOT NULL,
            publisher text NOT NULL,
            source_url text NOT NULL,
            overview_url text NOT NULL,
            jurisdiction text NOT NULL CHECK (jurisdiction = 'IN-CH'),
            source_version text NOT NULL,
            financial_year text,
            published_on date,
            sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            page_count integer NOT NULL CHECK (page_count > 0),
            imported_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (source_key, sha256)
        )
    """)
    op.execute("""
        CREATE TABLE government_passages (
            document_id bigint NOT NULL REFERENCES government_documents (id),
            page_number integer NOT NULL CHECK (page_number > 0),
            passage_number integer NOT NULL CHECK (passage_number > 0),
            body text NOT NULL CHECK (length(body) BETWEEN 1 AND 12000),
            searchable tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED,
            embedding vector(384),
            embedding_model text,
            CHECK ((embedding IS NULL) = (embedding_model IS NULL)),
            PRIMARY KEY (document_id, page_number, passage_number)
        )
    """)
    op.execute("CREATE INDEX government_passages_search_idx ON government_passages USING gin (searchable)")


def downgrade() -> None:
    op.drop_table("government_passages")
    op.drop_table("government_documents")
