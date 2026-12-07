-- EasySearch SQLite schema, version 3.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);
INSERT INTO schema_version(version)
SELECT 3 WHERE NOT EXISTS (SELECT 1 FROM schema_version);
UPDATE schema_version SET version = 3;

CREATE TABLE IF NOT EXISTS domains (
    domain_id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE,
    robots_txt TEXT,
    robots_checked_at TEXT,
    crawl_delay REAL,
    next_allowed_at REAL NOT NULL DEFAULT 0,
    last_request_at REAL,
    failure_count INTEGER NOT NULL DEFAULT 0,
    is_allowed INTEGER NOT NULL DEFAULT 1 CHECK (is_allowed IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pages (
    page_id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    canonical_url TEXT,
    domain TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    headings TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    clean_text TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'unknown',
    published_at TEXT,
    content_hash TEXT NOT NULL,
    raw_html TEXT NOT NULL DEFAULT '',
    duplicate_of_page_id INTEGER REFERENCES pages(page_id) ON DELETE SET NULL,
    indexed_at TEXT,
    status_code INTEGER,
    depth INTEGER NOT NULL DEFAULT 0,
    pagerank REAL NOT NULL DEFAULT 0.0,
    crawled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pages_domain ON pages(domain);
CREATE INDEX IF NOT EXISTS idx_pages_content_hash ON pages(content_hash);
CREATE INDEX IF NOT EXISTS idx_pages_crawled_at ON pages(crawled_at);
CREATE INDEX IF NOT EXISTS idx_pages_language ON pages(language);
CREATE INDEX IF NOT EXISTS idx_pages_indexed_at ON pages(indexed_at);
CREATE INDEX IF NOT EXISTS idx_pages_duplicate ON pages(duplicate_of_page_id);

CREATE TABLE IF NOT EXISTS links (
    link_id INTEGER PRIMARY KEY,
    source_page_id INTEGER NOT NULL,
    target_url TEXT NOT NULL,
    target_page_id INTEGER,
    anchor_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_page_id, target_url),
    FOREIGN KEY(source_page_id) REFERENCES pages(page_id) ON DELETE CASCADE,
    FOREIGN KEY(target_page_id) REFERENCES pages(page_id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_links_source ON links(source_page_id);
CREATE INDEX IF NOT EXISTS idx_links_target_page ON links(target_page_id);
CREATE INDEX IF NOT EXISTS idx_links_target_url ON links(target_url);

CREATE TABLE IF NOT EXISTS crawl_queue (
    queue_id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    priority REAL NOT NULL DEFAULT 0.0,
    depth INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'fetching', 'done', 'failed', 'skipped')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_fetch_at REAL NOT NULL DEFAULT 0,
    discovered_from TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_queue_ready
    ON crawl_queue(status, next_fetch_at, priority DESC);
CREATE INDEX IF NOT EXISTS idx_queue_depth ON crawl_queue(depth);

-- BM25 column weights will be applied in the query stage.
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    title,
    headings,
    body,
    url,
    tokenize = 'unicode61 remove_diacritics 0'
);
CREATE VIRTUAL TABLE IF NOT EXISTS vocabulary_fts USING fts5vocab(pages_fts, 'row');
