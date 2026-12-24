# MuseFlow Documentation & Decision Ledger

Single entry point for all binding user decisions and active architecture/specification documents in this repository. Read this ledger before proposing architecture changes, modifying ranking/streaming contracts, or touching indexing/privacy boundaries.

## User-Approved Anchors (`Authority: user-approved`)

Binding decisions approved by the owner. Never override silently; surface tradeoffs and obtain explicit approval before changing any row.

| Domain | Binding Decision / Anchor | Scope | Date | Canonical Doc |
| --- | --- | --- | --- | --- |
| Indexing | Zero-destruction in-place indexing: never silently rename, move, or delete user media files; physical changes require dry-run preview and explicit confirmation. | Scanner, organizer & API | 2026-04-01 | [architecture.md](architecture.md#part-i-user-design) |
| Domain Particle | `AssetUnit` particle conservation: feeds and players surface `AssetUnit` only; never expose orphan `.srt`/`.vtt`/`.lrc` or companion audio stems as standalone items. | Core entities, feeds & players | 2026-04-01 | [architecture.md](architecture.md#part-i-user-design) |
| Streaming | Media streams support HTTP `Range` (`206 Partial Content`); subtitle streaming transcodes on the fly to UTF-8 `text/vtt` with `UTF-8`/`GBK`/`GB18030` fallback. | Streaming endpoints | 2026-04-01 | [architecture.md](architecture.md#part-i-user-design) |
| Ranking & Telemetry | Single-source scoring (`evaluate_unit_score` shared by composite score and breakdown); dwell telemetry strictly capped at `min(max(0, dwell), MAX_DWELL_SECONDS)` (default `180.0`s). | `preference_engine.py` & recommenders | 2026-05-15 | [recommender_plugin.md](recommender_plugin.md#part-i-user-design) |
| Domain-Agnostic Core | `backend/app/` stays 100% generic (no vertical domain terms, catalog-code regexes, or creator aliases); custom rules load externally via `user_rules.json` or plugins (enforced by `test_architecture_boundaries.py`). | `backend/app/` | 2026-06-01 | [architecture.md](architecture.md#part-i-user-design) |
| External AI Boundary | Keep core deterministic; expose AI curation via MCP / structured triage preview and never upload raw media binaries to LLMs. | `ai_organizer.py` & MCP server | 2026-05-01 | [ai_triage_guide.md](ai_triage_guide.md#part-i-user-design) |
| Security & Cleanliness | Default bind `127.0.0.1:8765`; never combine `allow_origins=["*"]` with `allow_credentials=True`; never track media binaries, DBs, host paths, or private library metadata. | Config, API & Git tree | 2026-06-01 | [architecture.md](architecture.md#part-i-user-design) |

## Active Docs Routing Table

Every tracked design and specification doc under `docs/` is indexed here with its concrete read trigger.

| Document | Status | Authority | When to Read (Trigger) |
| --- | --- | --- | --- |
| [architecture.md](architecture.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | Before changing `AssetUnit`/`AssetFile` entity modeling, bundle detection, HTTP 206 streaming, WebVTT transcoding, or thumbnail pipelines. |
| [recommender_plugin.md](recommender_plugin.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | Before adding or modifying recommenders (`BaseRecommender`), scoring formulas, tag affinity propagation, cooldown rules, or dwell caps. |
| [ai_triage_guide.md](ai_triage_guide.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | Before modifying LLM directory topology inference (`/api/ai/analyze_folder`, `/api/ai/apply_triage`) or three-tier triage preview semantics. |
