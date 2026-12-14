# MuseFlow — Agent Operating Contract

Local-first, non-destructive DAM & streaming hub (FastAPI + SQLModel backend, Vue 3 + Vite + Tailwind v4 frontend, MCP server). Human docs: [README.md](README.md) / [README_CN.md](README_CN.md).

## Hard Invariants

1. **Zero-Destruction Indexing**: Never silently rename, move, or delete user media files; physical changes require explicit user confirmation via dry-run preview.
2. **AssetUnit Particle Conservation**: Feeds and players present `AssetUnit` only; never surface orphan `.srt`/`.vtt`/`.lrc` or companion audio stems as standalone feed items.
3. **Dwell Telemetry Cap**: Cap single-session dwell at `min(max(0, dwell), MAX_DWELL_SECONDS)` (`MAX_DWELL_SECONDS` env var, default `180.0`).
4. **HTTP 206 & WebVTT**: Media streams must support HTTP `Range` (`206 Partial Content`); subtitle streaming converts to UTF-8 `text/vtt` with encoding fallback (`UTF-8`, `GBK`, `GB18030`).
5. **External MCP Plugin-Only AI**: Keep core deterministic; expose deep curation via MCP (`backend/app/mcp/server.py`) and never upload raw media binaries to LLMs.
6. **Git Cleanliness & Zero Privacy Leaks**: Never track media binaries (`*.mp4`, `*.mp3`, `*.wav`, `*.sqlite3`, `*.db`), host paths, personal IPs, or private library titles/tags.
7. **Domain-Agnostic Core (Machine-Enforced)**: Keep `backend/app/` 100% generic. Never hardcode vertical domain terms, catalog-code regexes, or creator aliases in core; load all custom rules externally via `user_rules.json` (`MUSEFLOW_USER_RULES`, template `backend/rules.example.json`) or `MUSEFLOW_DATA_DIR/plugins/*_plugin.py`. Guarded by `backend/tests/test_architecture_boundaries.py`.
8. **Single-Source Scoring & Security**: `compute_unit_composite_score` and `get_unit_score_breakdown` share `evaluate_unit_score` (`preference_engine.py`). Default bind is `127.0.0.1:8765`; never combine `CORSMiddleware` `allow_origins=["*"]` with `allow_credentials=True`.

## Module Map & Design Pointers

- `backend/app/core/`: `config.py` (env config & lazy dirs), `db.py` (SQLite WAL), `user_rules.py` (external rules + configurable catalog-ID matcher), `taxonomy_presets.py`, `path_resolver.py`.
- `backend/app/services/`: `scanner.py`, `bundle_detector.py`, `series_projection.py`, `preference_engine.py`, `collection_rollup.py`, `reverse_tagger.py`, `tag_organizer.py`, `physical_organizer.py`, `projection_dsl.py`, `sync_engine.py`.
- `backend/app/plugins/`: `base.py`, `resonance.py`, `registry.py` (declarative `register_recommender` registry — no per-algorithm special cases).
- `backend/app/mcp/server.py`: Model Context Protocol server for external agents (`uv run python -m app.mcp.server`).
- `frontend/src/`: Vue 3 SPA with 2 themes (`Studio Dark`, `Studio Light` in `style.css` / `stores/themeStore.js`) and modular bilingual i18n (`frontend/src/i18n/`).
- Deep architecture & math specs (read before modifying streaming, bundles, or ranking):
  - [docs/architecture.md](docs/architecture.md) — entity model, HTTP 206, WebVTT, thumbnail pipeline.
  - [docs/recommender_plugin.md](docs/recommender_plugin.md) — `BaseRecommender` contract & exact scoring equations.
  - [docs/ai_triage_guide.md](docs/ai_triage_guide.md) — directory topology triage workflow.

## Verification Commands

```bash
# Backend unit + math + architecture boundary tests
cd backend && uv run pytest tests/ -v

# Frontend production build (must output frontend/dist/index.html)
cd frontend && pnpm install && pnpm build

# End-to-end verification script
./scripts/test.sh
```

## Delivery Checklist

- Keep UI colors bound to CSS theme variables (`var(--bg-surface)`, `var(--text-primary)`).
- Update docs, tests, and implementation in the same commit; never `git push` unless explicitly asked.
