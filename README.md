<div align="center">

# MuseFlow

Local-first, non-destructive media hub with composite bundle detection, LLM topology triage, and TikTok-style stream playback.

[![Family: *Flow](https://img.shields.io/badge/Family-*Flow-8A2BE2.svg)](https://github.com/mcocdaa)
[![CI Status](https://github.com/mcocdaa/MuseFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/mcocdaa/MuseFlow/actions)
[![Release](https://img.shields.io/github/v/release/mcocdaa/MuseFlow?include_prereleases&color=blue)](https://github.com/mcocdaa/MuseFlow/releases)
[![Python 3.13+](https://img.shields.io/badge/Python-3.13%2B-3776AB.svg?logo=python&logoColor=white)](backend/pyproject.toml)
[![Vue 3.5+](https://img.shields.io/badge/Vue-3.5%2B-4FC08D.svg?logo=vuedotjs&logoColor=white)](frontend/package.json)
[![Docker Ready](https://img.shields.io/badge/Docker-Ready-2496ED.svg?logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[English](README.md) · [简体中文](README_CN.md)

<img src="docs/assets/demo_museflow.gif" alt="MuseFlow Demo" width="840">

</div>

---

## Highlights

- **Zero-Destruction In-Place Indexing**: Indexes local directories, collections, and cross-collection virtual supersets directly on disk without renaming, moving, or locking your original media files.
- **Automatic Composite Bundle Binding**: Groups companion multitrack assets (`mp4 + srt + wav`, `mp3 + lrc`) into a single `AssetUnit [bundle]` with on-the-fly `.srt`/`.ass` to WebVTT subtitle transcoding and encoding auto-detection (`UTF-8`, `GBK`, `GB18030`).
- **4-Page Task-Oriented Workspace**:
  - **Discover (`漫游推荐`)**: Multi-facet tag filtering, series/flat display toggle, and pluggable recommender algorithms (**Discover**, **Resonance**, **Affinity**, **Flashback**).
  - **Library (`媒体资产`)**: Physical directory tree, dynamic taxonomy lens tree, batch operations, and full metadata inspector.
  - **Taxonomy (`标签体系`)**: Orthogonal classification dimensions, hierarchical tag trees, synonym aliases, and domain presets.
  - **Organize (`整理中心`)**: Dedicated workspace integrating **Projection Pipeline** (visual formula + non-destructive Dry-Run preview), **Folder Triage** (rule-driven folder normalization & workflow subfolder staging), and **Scan & Index Sync**.
- **2 Clean Themes (Studio Dark & Studio Light)**: Minimalist architectural surfaces with themed monochrome SVG line iconography (`lucide-vue-next`), `1px` hairline borders, and instant bilingual (`zh-CN` / `en-US`) live switching.
- **Anti-Hang Telemetry Dwell Cap**: Playback dwell telemetry is strictly capped at `min(dwell, 180s)` to prevent idle browser tabs from skewing recommendation weights.

<details>
<summary><b>📊 Why MuseFlow vs. Traditional Media Tools (Click to expand)</b></summary>

| Dimension | Traditional DAMs (Eagle / Billfish) | Home Theater (Jellyfin / Plex) | Cloud Photo Hubs (Immich) | **MuseFlow** |
| :--- | :--- | :--- | :--- | :--- |
| **Physical Files** | Proprietary vault import | Read-only mount | Date-tree reorganization | **Zero-destruction in-place indexing** |
| **Composite Bundles** | Fragmented orphan files | Single video focus | No multitrack pairing | **Atomic `mp4 + srt + wav` bundles** |
| **Directory Topology** | Manual tagging | Rigid folder scan | Chronological flattening | **LLM topology triage + dry-run preview** |
| **Consumption UI** | Dense grid only | TV poster wall | Timeline grid | **Waterfall + TikTok Vertical Reel + Audio Bar** |
| **Recommender** | None | Recently added only | None | **Pluggable (Discover / Resonance / Affinity / Flashback)** |

</details>

---

## 🚀 Quick Start

### Option 1: Docker Compose (1 Command)

```bash
cp .env.example .env && docker compose up -d --build
```

Open **`http://localhost:8765`** (or your configured `MUSEFLOW_PORT` in `.env`).

### Option 2: Local Dev (`uv` + `pnpm`)

```bash
cp .env.example .env
cd backend && uv sync && uv run python generate_samples.py
cd ../frontend && pnpm install && pnpm dev &
cd ../backend && uv run uvicorn app.main:app --reload --port 8765
```

<details>
<summary><b>⚙️ Environment Variables Reference</b></summary>

| Variable | Default | Description |
| :--- | :--- | :--- |
| `MUSEFLOW_HOST` | `127.0.0.1` | Server bind address (`0.0.0.0` in Docker for LAN access) |
| `MUSEFLOW_PORT` | `8765` | Backend & web UI port (default `8765`) |
| `MUSEFLOW_CORS_ORIGINS` | `http://localhost:5173,...` | Comma-separated allowed CORS origins (never pairs `*` with credentials) |
| `MUSEFLOW_DATA_DIR` | `backend/data` | SQLite database, thumbnails, and optional user rules/plugins directory |
| `MUSEFLOW_USER_RULES` | `backend/data/config/user_rules.json` | Optional external JSON rules file (template: `backend/rules.example.json`) |
| `MAX_DWELL_SECONDS` | `180.0` | Anti-hang telemetry dwell time cap per playback session |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API endpoint |
| `LLM_API_KEY` | `your_api_key_here` | API key for LLM directory topology triage |
| `LLM_MODEL` | `gpt-4o` | Model identifier (`grok-4.7`, `gpt-4o`, `claude-3-5-sonnet`, etc.) |

</details>

---

## 🤖 AI & API Usage

MuseFlow exposes a full REST API (interactive OpenAPI docs at `/docs`) and MCP server tools for autonomous agents:

```bash
# 1. List indexed atomic media assets (/api/assets)
curl -s "http://localhost:8765/api/assets?unit_type=video&limit=10" | jq .

# 2. Fetch personalized stream recommendations (/api/recommend)
curl -s "http://localhost:8765/api/recommend/feed?mode=unit&algorithm=affinity&limit=5" | jq .

# 3. Non-destructive dry-run topology triage evaluation (/api/organize/pipeline/evaluate)
curl -s -X POST "http://localhost:8765/api/organize/pipeline/evaluate" \
  -H "Content-Type: application/json" \
  -d '{
    "collection_id": 1,
    "pipeline": {
      "levels": [
        {"level_index": 0, "facet": "tag.domain", "fallback": "General"},
        {"level_index": 1, "naming": "{unit.title}%unique{}"}
      ]
    }
  }' | jq .
```

> **MCP Server & External Rules**: Run `cd backend && uv run python -m app.mcp.server` to launch the Model Context Protocol (MCP) server (`backend/app/mcp/server.py`) for Claude Desktop, Cursor, or other external coding agents. Domain-specific naming patterns and aliases are loaded strictly from external `user_rules.json` (see `backend/rules.example.json`) or optional plugins under `MUSEFLOW_DATA_DIR/plugins/*_plugin.py`.

---

## 📚 Documentation & License

- 🏛️ [System Architecture & Domain Model](docs/architecture.md)
- 🤖 [LLM Directory Topology Triage Guide](docs/ai_triage_guide.md)
- 🔌 [Pluggable Recommender & Telemetry Specification](docs/recommender_plugin.md)
- 🛠️ [AI Agent Guidelines](AGENTS.md) · [Contributing](CONTRIBUTING.md) · [Security Policy](SECURITY.md) · [Changelog](CHANGELOG.md)

Licensed under the [MIT License](LICENSE).
