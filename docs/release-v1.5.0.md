# v1.5.0 — Hybrid Search and Evidence-Based Review

## What changed

- Search 158 training passages locally, including public legal materials, regulatory excerpts, police case summaries and risk alerts.
- Enable optional hybrid search with OpenAI embeddings and Chinese keyword matching.
- Generate a review for a specific turn with up to two checked quotations. Open the cited passages or jump back to the conversation.
- Keep saved reports readable and upgrade previous knowledge reviews on demand.
- Fix three conversation-ending regressions involving stale clues, confirmed plans and unresolved requests.

## Upgrade notes

Existing D1 indexes remain usable. New installations should install both requirements files and run `python knowledge.py build`. This local command replaces any existing vector index. Online indexing and AI features send data to OpenAI and may incur charges. Use synthetic conversations and authorized materials only.

## Limitations

The app is a single-user training prototype. Citation checks verify text matches, not legal applicability. Automated tests use simulated API responses.

[Compare with v1.4.0](https://github.com/Misaka-14739/fraud-coach/compare/v1.4.0...v1.5.0)
