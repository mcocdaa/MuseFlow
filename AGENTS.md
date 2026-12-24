# MuseFlow — Agent Operating Contract

Local-first, non-destructive DAM & streaming hub (FastAPI + SQLModel backend, Vue 3 + Vite + Tailwind v4 frontend, MCP server). Human docs: [README.md](README.md) / [README_CN.md](README_CN.md).

## Navigation & Pre-Decision Gate (Read First)

- **Decision & Doc Ledger**: [docs/README.md](docs/README.md) — **read before any design choice, contract edit, scoring/streaming change, or deployment update** (lists all `Authority: user-approved` anchors and every active doc with concrete read triggers).
- **Parent / Umbrella Workspace Check**: Directory-based rule loaders stop at `.git`. Before cross-repo integration, port coordination, or release tasks, inspect `git rev-parse --show-superproject-working-tree` (or ancestor directories) for an umbrella `AGENTS.md`.

## Non-Negotiable Local Invariants

1. **Zero-Destruction & `AssetUnit` Conservation**: Never silently rename, move, or delete user media files (require dry-run preview + confirmation); feeds and players surface `AssetUnit` only (never orphan `.srt`/`.vtt`/`.lrc` or audio stems). See [docs/architecture.md](docs/architecture.md#part-i-user-design).
2. **Domain-Agnostic Core (Machine-Enforced)**: Keep `backend/app/` 100% generic — zero vertical domain terms, catalog-code regexes, or creator aliases; load custom rules externally via `user_rules.json` (`MUSEFLOW_USER_RULES`, template `backend/rules.example.json`) or `MUSEFLOW_DATA_DIR/plugins/*_plugin.py`. Guarded by `backend/tests/test_architecture_boundaries.py`.
3. **Single-Source Scoring & Dwell Cap**: `compute_unit_composite_score` and `get_unit_score_breakdown` share `evaluate_unit_score` (`preference_engine.py`); cap dwell at `min(max(0, dwell), MAX_DWELL_SECONDS)` (default `180.0`). See [docs/recommender_plugin.md](docs/recommender_plugin.md#part-i-user-design).
4. **HTTP 206, WebVTT & External AI Boundary**: Serve media via HTTP `Range` (`206`) and transcode subtitles to UTF-8 `text/vtt` (`UTF-8`/`GBK`/`GB18030`); keep core deterministic and never upload raw media binaries to LLMs. See [docs/ai_triage_guide.md](docs/ai_triage_guide.md#part-i-user-design).
5. **Security, Cleanliness & Frontend Hygiene**: Default bind `127.0.0.1:8765`; never combine `CORSMiddleware` `allow_origins=["*"]` with `allow_credentials=True`; never track media binaries (`*.mp4`, `*.mp3`, `*.wav`, `*.sqlite3`, `*.db`), host paths, or private library titles; bind all UI colors to CSS theme variables (`var(--bg-surface)`, `var(--text-primary)`), use native `<dialog>.showModal()` and top-layer `popover="manual"` tooltips/toasts, and guard shortcuts for CJK IME (`e.isComposing || e.keyCode === 229`).
6. **Documentation Hygiene**: Every tracked `docs/*.md` (other than `docs/README.md`) must declare `Status:` and `Authority:` in its first 10 lines and be indexed in [docs/README.md](docs/README.md). Standardize container orchestration on `compose.yaml` only.

## Verification Commands

```bash
# Backend unit + math + architecture boundary tests
cd backend && uv run --frozen pytest tests/ -v

# Frontend production build (must output frontend/dist/index.html)
cd frontend && pnpm install --frozen-lockfile && pnpm build

# Mechanical documentation guard & compose validation
python3 scripts/check_docs_architecture.py
docker compose config -q
```

Update docs, tests, and implementation in the same commit; never `git push` unless explicitly asked.
