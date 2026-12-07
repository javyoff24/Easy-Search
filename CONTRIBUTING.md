# Contributing

Thanks for helping improve EasySearch.

## Project principles

- No AI, LLMs, embeddings, or machine-learning ranking/search components.
- No paid APIs or mandatory API keys.
- Prefer deterministic, explainable information retrieval: crawling, parsing,
  inverted indexes, BM25, PageRank, lexical matching, and explicit heuristics.
- Keep the crawler polite, bounded, secure, and compliant with CRAWLING_POLICY.md.

## Development

1. Use Python 3.11 or newer.
2. Create a virtual environment and install requirements.txt.
3. Initialize a temporary SQLite database for tests.
4. Add or update tests for every behavior change.
5. Run python -m pytest -q before opening a pull request.
6. Keep documentation and .env.example in sync with configuration changes.

## Pull requests

- Explain the problem and expected behavior.
- Include steps to reproduce and test results.
- Keep changes focused; avoid unrelated formatting churn.
- Never include API keys, credentials, real user data, or production databases.
- Do not weaken robots/rate-limit checks without a documented safety review.

## Reporting bugs

Include Python version, OS, commit, command/API route, sanitized logs, and a
minimal reproduction. Remove personal data and secrets before sharing logs.
