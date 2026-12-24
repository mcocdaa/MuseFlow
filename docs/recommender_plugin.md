# Pluggable Recommendation Engine & Scoring Specification

> Status: active | Authority: mixed (Part I user-approved; Part II ai-derived)

MuseFlow separates recommendation policies behind a declarative plugin registry (`backend/app/plugins/registry.py`) and keeps all scoring equations in one single source of truth (`backend/app/services/preference_engine.py`).

---

## Part I: User Design

*Persistent owner intent (`Authority: user-approved`). Never silently overwrite, dilute, or drop.*

1. **Single-Source Scoring**: `compute_unit_composite_score` and `get_unit_score_breakdown` share `evaluate_unit_score` so ranking order and UI breakdown inspection never drift.
2. **Dwell Telemetry Cap**: Every single-session dwell event is capped at `min(max(0, dwell), MAX_DWELL_SECONDS)` (default `180.0` s) to prevent idle browser tabs from skewing weights.
3. **Declarative Plugin Registry**: Recommenders register cleanly behind `BaseRecommender` and `register_recommender(...)` with zero per-algorithm special cases in core routers.

---

## Part II: AI-Derived Implementation

*Replaceable implementation layer (`Authority: ai-derived`) serving Part I.*

## 1. Plugin Contract: `BaseRecommender`

Every recommender implements `BaseRecommender` (`backend/app/plugins/base.py`) and registers itself via `register_recommender(...)` in `backend/app/plugins/registry.py`:

```python
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from sqlmodel import Session
from app.models.entities import AssetUnit

class BaseRecommender(ABC):
    name: str = "base"
    display_name: str = "基础推荐"
    description: str = "推荐算法基类"

    @abstractmethod
    def recommend(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AssetUnit]:
        """Return ordered AssetUnits matching context filters."""

    @abstractmethod
    def recommend_series(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Return ordered series projection cards (see app/services/series_projection.py)."""
```

---

## 2. Built-in Recommendation Plugins

Registered dynamically in `RECOMMENDERS`:

1. **`DiscoverRecommender` (`discover`)**: Random full-library shuffle for serendipitous exploration.
2. **`ResonanceRecommender` (`resonance`)**: Combines single-source composite preference scoring, bounded IDF-normalized tag affinity propagation, fatigue/cooldown filtering, and unplayed discovery boost for both `recommend` and `recommend_series`.
3. **`AffinityRecommender` (`affinity`)**: Deterministic ranking by favorite flag, effective rating, and cumulative dwell time.
4. **`MemoryFlashbackRecommender` (`flashback`)**: Surfaces least-viewed and oldest indexed units first.

---

## 3. Formal Scoring Specification (`preference_engine.py`)

### 3.1 Parameters & Assumptions

- **Single Source of Truth**: Both `compute_unit_composite_score` and `get_unit_score_breakdown` delegate to `evaluate_unit_score -> evaluate_composite_components`, guaranteeing zero drift between ranking scores and UI breakdown inspection.
- **Timezone Normalization**: All timestamps (naive SQLite or tz-aware UTC) are coerced to UTC via `_to_utc()` before subtraction.
- **Dwell Cap**: Telemetry ingestion caps every single dwell event at `min(max(0, dwell), MAX_DWELL_SECONDS)` (`MAX_DWELL_SECONDS` env var, default `180.0` s).
- **Constants**: $\lambda = 0.03\text{ day}^{-1}$ (`RATING_DECAY_LAMBDA`), $\alpha_{\text{loyalty}} = 0.15$ (`LOYALTY_MULTIPLIER_BASE`), $K_{\max} = 5$ (`MAX_LOYALTY_REPEATS`), $\rho_{\text{parent}} = 0.4$ (`PARENT_PROPAGATION_DECAY`).

### 3.2 Composite Preference Score (Empirical Heuristic)

Given rating events $\{(r_i, t_i)\}_{i=1}^{N}$ with $r_i \in [1, 5]$ and elapsed age $\Delta t_i = \max(0, (t_{\text{now}} - t_i)/86400)$:

$$w_i = e^{-\lambda \Delta t_i}, \qquad R_{\text{eff}} = \mathrm{round}_1\!\left(\mathrm{clip}_{[1,5]}\!\left(\frac{\sum_{i=1}^N w_i r_i}{\sum_{i=1}^N w_i}\right)\right)$$

(falling back to `unit.rating` when $N = 0$).

- **Explicit score** (bounded repeat-rating loyalty; $N=1 \implies B_{\text{loyalty}} = 0$):
  $$S_{\text{base}} = 10 \cdot R_{\text{eff}}, \quad B_{\text{fav}} = 30 \cdot \mathbb{1}_{\text{fav}}, \quad \bar{w} = \frac{1}{N}\sum_{i=1}^{N} w_i$$
  $$M_{\text{loyalty}} = 1 + \alpha_{\text{loyalty}} \cdot \min(K_{\max}, \max(0, N - 1)) \cdot \bar{w}, \qquad B_{\text{loyalty}} = S_{\text{base}} \cdot (M_{\text{loyalty}} - 1)$$
  $$S_{\text{explicit}} = S_{\text{base}} + B_{\text{fav}} + B_{\text{loyalty}}$$
- **Implicit score**:
  $$S_{\text{implicit}} = 8 \ln(1 + V) + 6 \ln\!\left(1 + \frac{D}{60}\right) + 15 \cdot \mathbb{1}[\tau > 10 \land D \ge 1.5\tau]$$
  where $V$ is `view_count`, $D$ is `total_dwell_seconds`, and $\tau$ is `duration_seconds`.
- **Cooldown & fatigue**:
  $$F = \begin{cases} 0.4 & \text{if } \Delta t_{\text{last\_view}} < 3\text{ days and } V \ge 5 \\ 1.0 & \text{otherwise} \end{cases}$$
  $$S_{\text{comp}} = \begin{cases} 0 & \text{if in active cooldown} \\ (S_{\text{explicit}} + S_{\text{implicit}}) \cdot F & \text{otherwise} \end{cases}$$

### 3.3 Bounded Tag Affinity & Resonance Score

Let $N_{\text{corpus}}$ be total units in the library and $\mathrm{df}(t)$ be the number of units linked to tag $t$. For each tag linked to active units with link weight $\omega_{u,t} = (1.0 \text{ if primary else } 0.7) \cdot \text{confidence}_{u,t}$:

$$\bar{S}(t) = \frac{\sum_{u} S_{\text{comp}}(u)\,\omega_{u,t}}{\sum_{u} \omega_{u,t}}, \qquad \mathrm{idf}(t) = \ln\!\left(1 + \frac{N_{\text{corpus}}}{1 + \mathrm{df}(t)}\right), \qquad A_{\text{raw}}(t) = \bar{S}(t)\,\mathrm{idf}(t)$$

Ancestor tags receive decayed propagation $\rho_{\text{parent}}^d A_{\text{raw}}(t)$ along parent edges guarded by a `visited` set (guaranteed termination on cyclic tag graphs). The final profile is normalized into $(0, 1]$:

$$A(t) = \frac{A_{\text{prop}}(t)}{\max_{t'} A_{\text{prop}}(t')} \in (0, 1]$$

For any candidate unit or series card with tag set $T(u)$ and composite score $S_{\text{comp}}$ (zero if in cooldown):

$$\bar{A}(u) = \begin{cases} 0 & \text{if } T(u) = \emptyset \\ \frac{1}{|T(u)|}\sum_{t \in T(u)} A(t) & \text{otherwise} \end{cases} \in [0, 1]$$

$$S_{\text{res}}(u) = 0.4 \cdot S_{\text{comp}}(u) + 0.6 \cdot \bigl(100\,\bar{A}(u)\bigr) + 25\,\bar{A}(u)\,\mathbb{1}[V(u) = 0]$$

This guarantees corpus-size invariance, anti-tag-spam boundedness, and unit/series dimensional parity.
