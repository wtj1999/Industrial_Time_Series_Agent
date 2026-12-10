import sqlite3

def initialize_knowledge(db: sqlite3.Connection):
    db.executescript('''
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS knowledge_bases (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, author TEXT NOT NULL,
            title TEXT NOT NULL, description TEXT NOT NULL,
            installed_from TEXT, updated_at TEXT NOT NULL,
            UNIQUE(owner, installed_from)
        );
        CREATE INDEX IF NOT EXISTS owned_knowledge ON knowledge_bases(owner, updated_at DESC);
        CREATE TABLE IF NOT EXISTS knowledge_documents (
            id TEXT PRIMARY KEY, filename TEXT NOT NULL, original BLOB NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('queued','indexing','ready','failed')),
            chunk_count INTEGER NOT NULL DEFAULT 0, error TEXT, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS queued_knowledge ON knowledge_documents(created_at, id) WHERE status='queued';
        CREATE TABLE IF NOT EXISTS knowledge_base_documents (
            base_id TEXT NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
            document_id TEXT NOT NULL REFERENCES knowledge_documents(id),
            PRIMARY KEY(base_id, document_id)
        );
        CREATE INDEX IF NOT EXISTS knowledge_document_bases ON knowledge_base_documents(document_id);
        CREATE TABLE IF NOT EXISTS knowledge_publications (
            id TEXT PRIMARY KEY, base_id TEXT NOT NULL UNIQUE REFERENCES knowledge_bases(id) ON DELETE CASCADE,
            title TEXT NOT NULL, description TEXT NOT NULL, author TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS knowledge_publication_documents (
            publication_id TEXT NOT NULL REFERENCES knowledge_publications(id) ON DELETE CASCADE,
            document_id TEXT NOT NULL REFERENCES knowledge_documents(id),
            PRIMARY KEY(publication_id, document_id)
        );
        CREATE INDEX IF NOT EXISTS knowledge_document_publications ON knowledge_publication_documents(document_id);
        UPDATE knowledge_documents SET status='queued' WHERE status='indexing';
        COMMIT;
    ''')
