<div align="center">
  <img src="assets/easysearch-logo.svg" width="104" height="104" alt="EasySearch logo">
  <h1>EasySearch</h1>
  <p><strong>A fast, classic, multilingual web search engine — built without AI or paid APIs.</strong></p>
  <p><a href="https://easysearch-demo.onrender.com"><strong>Live Demo</strong></a> · <a href="https://easysearch-demo.onrender.com/search">Search</a> · <a href="https://easysearch-demo.onrender.com/api/status">API Status</a> · <a href="https://github.com/javyoff24/Easy-Search/issues">Report a bug</a></p>
  <p><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+"> <img src="https://img.shields.io/badge/License-MIT-green.svg" alt="MIT License"> <img src="https://img.shields.io/badge/Search-BM25%20%2B%20PageRank-2F6BFF" alt="BM25 and PageRank"> <img src="https://img.shields.io/badge/AI-None-555555" alt="No AI"></p>
</div>

![EasySearch preview](assets/easysearch-preview.svg)

## About

EasySearch is an open-source search engine project focused on classic information retrieval. It discovers pages with a respectful crawler, extracts and indexes content, then ranks matches using BM25 text relevance and PageRank link analysis. It supports Uzbek (Latin and Cyrillic), Russian, and English content.

**No AI, LLMs, machine learning, embeddings, paid search APIs, or API keys.** The goal is to keep search understandable, reproducible, self-hostable, and free to run with open-source software.

## Quick links

| Resource | Link |
|---|---|
| Live search demo | https://easysearch-demo.onrender.com |
| Search page | https://easysearch-demo.onrender.com/search |
| API status and index diagnostics | https://easysearch-demo.onrender.com/api/status |
| JSON search API | https://easysearch-demo.onrender.com/api/search?q=yangiliklar |
| Autocomplete API | https://easysearch-demo.onrender.com/api/suggest?q=yang |
| Source code | https://github.com/javyoff24/Easy-Search |
| Issues / bug reports | https://github.com/javyoff24/Easy-Search/issues |
| Discussions | https://github.com/javyoff24/Easy-Search/discussions |
| Releases | https://github.com/javyoff24/Easy-Search/releases |
| MIT License | [LICENSE](LICENSE) |
| Crawler policy | [CRAWLING_POLICY.md](CRAWLING_POLICY.md) |
| Security policy | [SECURITY.md](SECURITY.md) |
| Contributing guide | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Features

- **Respectful crawling:** asynchronous crawling, persistent frontier, robots.txt checks, per-domain delays, bounded queues and response sizes.
- **Multilingual parsing:** Uzbek Latin/Cyrillic, Russian and English language heuristics.
- **Full-text indexing:** SQLite FTS5 inverted index with snippets and duplicate handling.
- **Document search:** extracts text from PDF, DOCX, and TXT files and indexes it alongside web pages; scanned PDFs without an embedded text layer are reported rather than silently indexed empty.
- **Classical ranking:** BM25 relevance, PageRank link authority, title matching and domain diversity.
- **Query helpers:** Unicode normalization, Uzbek transliteration variants, lexical typo correction and autocomplete.
- **Web interface and API:** responsive search UI, pagination, language filtering and JSON endpoints.
- **Open source:** MIT licensed; no paid APIs or API keys required.

## Current demo limitations

The hosted demo searches its **own local index**, not the entire live internet. Search coverage depends on which pages have been crawled and successfully indexed. The current Render free service uses ephemeral storage, so its SQLite index can be lost after a restart or redeploy and may need to be rebuilt. The demo is for experimentation, not a claim of internet-wide coverage or production-scale availability.

---

# EasySearch

EasySearch is a learning-focused classic web search engine for Uzbek (Latin and
Cyrillic), Russian, and English websites.

The search engine uses traditional information retrieval only: crawling,
parsing, an inverted index, BM25, link analysis with PageRank, and lexical typo
tolerance. There is no AI, LLM, machine-learning model, paid API, or API key.

## Requirements

- Python 3.11+
- SQLite compiled with FTS5 support
- A normal laptop; initial development targets 8 GB RAM

## Project layout

```text
easy-search/
├── easysearch/
│   ├── __init__.py
│   ├── config.py
│   ├── crawler/
│   ├── parser/
│   ├── indexer/
│   ├── ranking/
│   ├── query/
│   ├── web/
│   └── db/
│       ├── __init__.py
│       ├── database.py
│       └── schema.sql
├── tests/
├── scripts/
├── data/                 # generated locally; excluded from Git
├── requirements.txt
└── README.md
```

## Stage 1: set up locally

Create and activate a virtual environment:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
# PDF extraction uses the open-source pypdf library.
```

Initialize the SQLite database:

```bash
python -c "from easysearch.db.database import initialize_database; initialize_database(); print('Database ready')"
```

This creates `data/easysearch.sqlite3`. SQLite runs in WAL mode, enforces foreign
keys, and uses a busy timeout. The persistent crawl queue is designed to let
future crawler workers resume after interruption.

## Initial configuration

Defaults are intentionally laptop-friendly:

- 20 crawler workers
- Minimum 1 second between requests to the same domain
- 2 MiB maximum response body
- 20 second total request timeout
- 3 retries with exponential backoff
- 10,000 page limit
- Maximum link depth of 5

Environment variables:

| Variable | Default | Purpose |
|---|---:|---|
| `EASYSEARCH_DB_PATH` | `data/easysearch.sqlite3` | SQLite database path |
| `EASYSEARCH_WORKERS` | `20` | Concurrent crawler workers |
| `EASYSEARCH_DOMAIN_DELAY` | `1.0` | Minimum seconds between same-domain requests |
| `EASYSEARCH_SEEDS` | empty | Comma-separated seed URLs |
| `EASYSEARCH_ALLOWED_DOMAINS` | empty | Comma-separated allowed hostnames |
| `EASYSEARCH_MAX_DEPTH` | `5` | Maximum depth from a seed |
| `EASYSEARCH_MAX_PAGES` | `10000` | Maximum pages to crawl |

Before crawling real websites, replace the example contact URL in the User-Agent
with a real project information/contact page. Respect robots.txt, site terms,
and the configured per-domain delay. Do not crawl sites that disallow it.

## Stage 2: run the crawler

Set a real contact URL in `EASYSEARCH_USER_AGENT` before crawling. Start with a small, explicitly permitted site:

```bash
# Optional: restrict the crawl to one site and set a seed
export EASYSEARCH_ALLOWED_DOMAINS=example.com
export EASYSEARCH_USER_AGENT='EasySearchBot/0.1 (+https://your-domain.example/bot; contact: you@example.com)'
python -m easysearch.crawler.cli --seed https://example.com/
```

On Windows PowerShell, use `$env:EASYSEARCH_ALLOWED_DOMAINS="example.com"` and set the other variables similarly. You can pass multiple `--seed` arguments. The crawler stores its frontier in SQLite, so queued URLs survive restarts; HTML pages are saved with their raw HTML; supported PDF, DOCX, and TXT documents are stored as bounded binary content for Stage 3. Ctrl+C / SIGTERM stops workers and re-queues any item interrupted during a fetch.

The crawler uses a persistent robots.txt cache (24-hour TTL), fails closed if robots.txt cannot be fetched, obeys the configured delay and any robots Crawl-delay, rechecks robots rules on redirects, restricts requests to public hosts, streams responses under the configured byte limit, and retries transient HTTP/network failures with exponential backoff. The allowlist is recommended for early runs. Do not use it against sites without permission.

## Stage 3: parse and index crawled pages

After the crawler has saved HTML, build the searchable FTS5 index:

```bash
python -m easysearch.indexer.cli
```

The parser extracts the title, meta description, headings, main text, canonical URL and publication date from HTML. PDF, DOCX, and plain-text responses are also extracted and indexed; PDF page extraction is bounded to 1,000 pages and 2 million characters. Scanned/image-only PDFs are not OCR'd and are reported as extraction failures. It detects Uzbek Latin/Cyrillic, Russian and English using deterministic language detection plus Uzbek-specific script/word rules. FTS5 indexes title, headings, body and URL. Exact normalized-text duplicates are retained in the pages table but only one copy is placed in the search index; duplicate rows point to their original page. New crawls mark the page as pending for re-indexing.

To rebuild all parsed fields and the FTS index from stored HTML and supported stored documents:

```bash
python -m easysearch.indexer.cli --rebuild
```

Use `--batch-size 250` to adjust the number of pages processed per batch. The parser does not execute JavaScript; pages requiring client-side rendering are outside this stage.


## Stage 4: multilingual query normalization

The query package provides deterministic, offline normalization helpers:

- Standardizes Unicode and common Uzbek apostrophe variants.
- Converts Uzbek Latin and Cyrillic forms in both directions, including
  `o'`, `g'`, `sh`, `ch`, `ng`, and common `ya/yu` combinations.
- Produces distinct Latin/Cyrillic query variants.
- Tokenizes Unicode words and optionally removes Uzbek, Russian, or English
  stopwords.
- Applies small, conservative suffix rules for Uzbek, Russian, and English.
  These are lightweight heuristics, not full linguistic stemmers.

Example:

```python
from easysearch.query import normalize_tokens, query_variants

print(query_variants("O'zbekiston yangiliklari"))
print(normalize_tokens("Bu kitoblar va yangiliklar", "uz-Latn"))
```

The normalization layer is independent of the crawler and indexer. Search
integration will consume these helpers in Stage 5; this stage does not yet
execute database searches.


## Stage 5: BM25 search and snippets

Search indexed pages with SQLite FTS5:

```python
from easysearch.query import SearchEngine

engine = SearchEngine()
response = engine.search("O'zbekiston yangiliklari", limit=10)

print(f"{response.total} results")
for item in response.results:
    print(item.title, item.url, item.snippet, item.score)
```

The search layer builds safely quoted FTS expressions from user text, searches
Latin/Cyrillic query variants, and ranks results with SQLite's BM25 function.
Title and headings receive higher weights than body text and URL. It returns
highlighted body snippets, total result count, language filtering, and bounded
pagination. Lower BM25 rank values are better matches.

This is retrieval over pages indexed in Stage 3; it does not crawl the web on
demand. The query stemming helpers from Stage 4 are not applied to indexed text
because the index currently stores original forms. Applying stems only to
queries could reduce recall; a later indexing upgrade can add matching
normalized fields on both sides.


## Stage 6: PageRank and blended ranking

After crawling and indexing, calculate PageRank from the internal link graph:

```bash
python -m easysearch.ranking.pagerank
```

The command stores PageRank scores in `pages.pagerank`. Search results now
combine normalized FTS5 BM25 relevance, PageRank, and title-term coverage.
The default weights are configurable in `RankingConfig`. Results are then
diversified with a configurable maximum number of results per hostname.

The search API's `score` is the blended score (higher is better); the raw BM25
rank remains an internal retrieval signal (lower is better). PageRank must be
recalculated after a substantial crawl/index update to reflect newly discovered
links. The candidate ranking pool is capped at 5,000 matches to bound memory
use on a normal laptop.

Suggested local workflow:

```bash
python -m easysearch.crawler.cli --seed https://permitted.example/
python -m easysearch.indexer.cli
python -m easysearch.ranking.pagerank
```

Only crawl sites that permit it, and configure a real crawler contact in the
User-Agent before starting.



## Stage 7: FastAPI search interface

Run the web application locally:

```bash
uvicorn easysearch.web.app:app --reload
```

Open `http://127.0.0.1:8000/search`. The responsive interface includes a
minimal search page, highlighted result snippets, result counts, and pagination.
The JSON endpoint is available at `/api/search?q=O%27zbekiston&limit=10`;
`/health` provides a lightweight service/database connectivity check.

Optional query parameters:

- `q`: search text (up to 300 characters).
- `limit`: JSON page size from 1 to 50 (default 10).
- `offset`: JSON result offset (default 0).
- `language`: `uz-Latn`, `uz-Cyrl`, `ru`, `en`, or `unknown`.
- HTML pagination uses `page` and `language`.

The interface searches only the local SQLite index; it does not fetch the live
web for each query. Crawl permitted sites, run the indexer, and refresh PageRank
before expecting those pages to appear. Set `EASYSEARCH_DB_PATH` if the
database is stored outside the default project data directory. The API and
HTML interface need no API keys or paid services.

## Stage 8: spelling correction, autocomplete, and performance

EasySearch now uses offline lexical spelling correction from terms already
present in its FTS5 vocabulary. If a query has no results, it tries a
conservative correction using minimum token length, bounded edit distance,
and a similarity threshold. The corrected query is used only when it returns
real results. No external service or ML model is involved.

Autocomplete is available at `/api/suggest?q=yang` and is connected to the
search box with a short debounced browser request. Suggestions come from the
local indexed vocabulary and are ordered by document frequency.

After large indexing batches, optimize the FTS5 index:

```bash
python -m easysearch.query.maintenance
```

This merges FTS index segments and runs SQLite planner optimization. A
composite filter index also helps language and duplicate-page filtering.
Benchmark against a representative local corpus before changing ranking
weights or increasing crawler concurrency.

## Delivery stages

1. Project structure, requirements, configuration, and SQLite schema.
2. Async crawler, persistent frontier, robots.txt, and per-domain rate limits.
3. HTML parser, FTS5 indexing, and content deduplication. (implemented)
4. Uzbek normalization, transliteration, stemming, stopwords, and tests. (implemented)
5. Query parsing, BM25 search, and snippets. (implemented)
6. PageRank and final ranking. (implemented)
7. FastAPI search interface. (implemented)
8. Typo correction, autocomplete, and performance tuning. (implemented)
9. PDF, DOCX, and plain-text document extraction and indexing. (implemented)
10. Scaling and optional JS rendering/search-backend migration.

Each stage is delivered for review before moving to the next.

## Stage 10: bounded crawling, batch indexing, and operations

The crawler now applies backpressure instead of allowing discovered links to
grow the pending queue without a limit. It caps links extracted from one page,
caps the combined queued/in-flight frontier, and reports how many discovered URLs were not enqueued because they were duplicates or the queue cap was reached.
Worker concurrency is capped at 64 even when configured from the environment.
Defaults are deliberately conservative for a single laptop.

Additional environment variables:

| Variable | Default | Purpose |
|---|---:|---|
| `EASYSEARCH_MAX_LINKS_PER_PAGE` | `500` | Maximum allowed links extracted from one HTML page |
| `EASYSEARCH_MAX_QUEUED_URLS` | `100000` | Maximum queued plus in-flight URLs |\n| `EASYSEARCH_MAX_SITEMAPS_PER_DOMAIN` | `5` | Maximum sitemap files checked per site (0 disables sitemap discovery) |\n| `EASYSEARCH_MAX_SITEMAP_URLS` | `2000` | Maximum URLs imported from sitemaps per site (0 disables import) |
| `EASYSEARCH_WORKERS` | `20` (hard cap 64) | Concurrent workers |

The crawler also imports a bounded number of URLs from `Sitemap:` directives in robots.txt (or `/sitemap.xml` when no directive exists), including one level of sitemap indexes. Sitemap files and target URLs are checked against the domain allowlist and robots rules; URL imports share the normal queue cap and are deduplicated. Set `EASYSEARCH_MAX_SITEMAPS_PER_DOMAIN=0` or `EASYSEARCH_MAX_SITEMAP_URLS=0` to disable this feature.\n\nThe crawler summary includes fetched/failed/skipped counts,
URLs not enqueued (duplicates or queue cap), remaining queued items, elapsed time, and pages per second.
The indexer now commits each bounded batch once, with per-page savepoints so a
single malformed document does not discard other successful pages in that batch.
Tune indexing with `python -m easysearch.indexer.cli --batch-size 250`;
increase batch size gradually because each batch retains its raw HTML rows in
memory while parsing.

Useful operational checks:

```bash
# Crawl a small permitted domain first
EASYSEARCH_MAX_PAGES=1000 EASYSEARCH_MAX_QUEUED_URLS=5000 \
  python -m easysearch.crawler.cli --seed https://permitted.example/

# Index in moderate batches
python -m easysearch.indexer.cli --batch-size 250

# Optimize FTS5 and SQLite planner statistics
python -m easysearch.query.maintenance
```

SQLite WAL is appropriate for a single-node deployment and modest write
concurrency. It is not a distributed queue or a horizontally scalable storage
cluster. PageRank loads the internal-link graph into memory using standard Python
data structures; very large corpora need a disk-backed/distributed graph
algorithm or a different graph store. For a multi-machine crawler, split work by host/domain and move the
frontier, page store, and graph to services designed for concurrent distributed
access before increasing worker counts. Do not simply raise concurrency: keep
robots rules and host delays authoritative.

## Stage 10: improved classical ranking quality

The ranking layer now uses a robust BM25 calibration rather than min/max
normalization. It converts BM25 distance from the best candidate into a smooth
exponential relevance score using the median positive distance as its scale.
This prevents a single unusually strong or weak match from flattening the rest
of the result set. PageRank is log-compressed before blending, so high-degree
hubs have less ability to overwhelm text relevance.

A small exact-phrase signal is also included when the normalized query phrase
appears in a result title or description. It is deterministic string matching,
not semantic search or machine learning. The existing title-term coverage and
domain diversity remain active.

Ranking weights can be adjusted in `RankingConfig`:

| Weight | Default | Signal |
|---|---:|---|
| `bm25_weight` | 1.00 | FTS5 text relevance |
| `pagerank_weight` | 0.15 | Internal link authority |
| `title_match_weight` | 0.25 | Query-term coverage in title |
| `exact_phrase_weight` | 0.10 | Exact normalized phrase in title/description |

Treat these as starting values, not universal constants. Evaluate on a hand-
checked query set containing Uzbek Latin/Cyrillic, Russian, and English queries.
Record expected relevant URLs and compare precision@10 and reciprocal rank
before changing weights. Recompute PageRank after a meaningful crawl/index
update. No AI, LLM, embedding, or ML ranking is used.


## Indexing diagnostics and recovery

The indexer distinguishes successfully searchable FTS5 documents from pages
that were merely crawled. Check the live diagnostic endpoint:

```text
GET /api/status
```

Important fields:
- `indexed_pages`: actual rows in the FTS5 search index (not just pages with a timestamp).
- `pending_index_pages`: saved HTML that still needs parsing/indexing, including legacy rows that were incorrectly marked indexed.
- `index_failed_pages`: rows whose latest parse/index attempt failed.
- `empty_pages`: pages successfully processed but containing no useful text.
- `pages_without_html`: page records that do not have saved HTML.

Run the indexer again to retry failed and pending pages:

```bash
python -m easysearch.indexer.cli --batch-size 100
```

Use `--skip-failed` to avoid retrying rows with a recorded error. Use
`--rebuild` only when you intentionally want to rebuild all parsed fields and
the FTS index from saved raw HTML. Index failures are recorded in
`pages.index_error`; they are no longer falsely marked as successfully indexed.
The recovery path also repairs older rows that had an indexed timestamp but no
corresponding FTS document.

## Deployment and storage warning

The public demo is hosted on Render. A free web-service filesystem is
ephemeral: SQLite data can disappear on a restart or redeploy. Do not treat a
free ephemeral instance as a durable search index. A stable deployment needs a
persistent disk (or a deliberate external storage architecture), backups, and
a configured crawler identity/contact. Keep the crawler disabled until those
requirements are met. Search requests query the local index; they do not crawl
the internet on demand.

## License, policies, and security

EasySearch is released under the MIT License; see [LICENSE](LICENSE).
Crawler operators must follow [CRAWLING_POLICY.md](CRAWLING_POLICY.md).
Security vulnerability reporting is described in [SECURITY.md](SECURITY.md),
and development rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Quality checks

Run the full test suite with:

```bash
python -m pytest -q
```

GitHub Actions runs the tests on Python 3.11 and 3.12 and verifies that the
runtime SQLite build includes FTS5. The project should not be described as
production-ready until CI passes, indexing/search is exercised against a
representative corpus, and persistent storage plus operational monitoring are
configured.


## API safety and rate limits

The public read-only endpoints use an in-process sliding-window rate limiter keyed by the connecting client address. Default limits are:

| Endpoint | Limit |
| --- | ---: |
| `GET /api/search` | 60 requests / minute |
| `GET /api/suggest` | 90 requests / minute |
| `GET /api/status` | 30 requests / minute |
| `GET /search` | 120 requests / minute |

A limited request receives HTTP `429`, a `Retry-After` header, and `X-RateLimit-Limit` / `X-RateLimit-Remaining` headers. API responses are marked `Cache-Control: no-store`. The app also sets baseline browser security headers and does not trust client-supplied `X-Forwarded-For` values.

**Deployment note:** limits are process-local and reset on restart. They are suitable for the current single-instance demo, but are not a shared/global quota across multiple workers or instances. A production multi-instance deployment should move counters to a shared store or enforce limits at a trusted reverse proxy.
