# EasySearch Crawler Policy

EasySearch is a classic-information-retrieval search engine. This policy describes
the expected behavior of every crawler deployment.

## Before crawling

- Crawl only public pages the operator is legally and contractually allowed to access and index.
- Read each host's terms, robots.txt, copyright notices, and applicable law before adding it as a seed.
- Use a truthful, stable User-Agent with a working project information page and operator contact address. Never impersonate another crawler.
- Start with a small domain allowlist and conservative page/depth limits.
- Do not crawl authenticated, private, paywalled, personal, or access-controlled content.

## Robots and politeness

- Respect robots rules. A robots fetch or parse failure must fail closed.
- Honor Crawl-delay where supplied and keep a conservative per-host delay.
- Back off on 429 and transient 5xx responses; stop when a host asks the crawler to stop.
- Do not bypass CAPTCHAs, bot challenges, access controls, or rate limits.
- Do not follow redirects outside the configured domain allowlist.
- Enforce response-size, queue, depth, and page-count limits.

## Data and takedowns

- Store only the minimum page data needed for search and source attribution.
- Provide a contact route for indexing complaints, corrections, and removal requests.
- Honor valid takedown requests promptly and record the action.
- Do not expose crawl queue internals, raw HTML, or private operational data through public endpoints.

## Operator checklist

1. Set EASYSEARCH_USER_AGENT to a real contact identity.
2. Set EASYSEARCH_ALLOWED_DOMAINS explicitly.
3. Verify robots.txt and site terms for every seed.
4. Keep concurrency and domain delay conservative.
5. Monitor /api/status, logs, and storage use.
6. Keep a persistent, backed-up database volume. A temporary filesystem is not suitable for a durable search index.

This is operational guidance, not legal advice. The deployment operator is
responsible for compliance in each jurisdiction and for every target site.
