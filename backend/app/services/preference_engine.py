"""
MuseFlow Preference & Resonance Engine (灵眸偏好与共鸣推荐引擎)

Single-source mathematical scoring model:
1. Composite Scoring (Unit & Series): Explicit (time-decayed rating, favorite, bounded loyalty)
   + Implicit (logarithmic replay & dwell收益, loop bonus), modulated by cooldown & fatigue.
   Both `compute_unit_composite_score` and `get_unit_score_breakdown` delegate to
   `evaluate_unit_score` so total score and breakdown sum are structurally identical.
2. Fatigue & Cooldown Penalty: explicit cooldown window + recent overplay damping.
3. Bounded Tag Affinity Profiling & Propagation: IDF-weighted corpus-invariant mean affinity
   normalized to (0, 1], with cycle-safe parent-tag upward propagation.
4. Resonance Scoring: dimensionally balanced blend of composite score, normalized tag affinity
   in [0, 100], and affinity-proportional unplayed discovery bonus in [0, 25].
"""

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Union
from sqlmodel import Session, func, select
from app.models.entities import AssetUnit, AssetUnitTagLink, Tag, TelemetryLog

# Scoring constants (single source of truth)
RATING_DECAY_LAMBDA = 0.03  # ~50% weight after 23 days
LOYALTY_MULTIPLIER_BASE = 0.15
MAX_LOYALTY_REPEATS = 5  # Max repeat-rating bonus steps (N-1 capped at 5)
EXPLICIT_RATING_WEIGHT = 10.0
FAVORITE_BONUS = 30.0
IMPLICIT_VIEW_WEIGHT = 8.0
IMPLICIT_DWELL_WEIGHT = 6.0
LOOP_BONUS = 15.0
LOOP_MIN_DURATION_SECONDS = 10.0
LOOP_DWELL_RATIO = 1.5
FATIGUE_WINDOW_DAYS = 3.0
FATIGUE_MIN_VIEWS = 5
FATIGUE_DAMPING_FACTOR = 0.4
PARENT_PROPAGATION_DECAY = 0.4
TAG_AFFINITY_SCALE = 100.0
RESONANCE_COMPOSITE_WEIGHT = 0.4
RESONANCE_AFFINITY_WEIGHT = 0.6
DISCOVERY_BONUS_MAX = 25.0


def _to_utc(dt: datetime) -> datetime:
    """Coerce naive or timezone-aware datetime to UTC-aware datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_rating_events(
    unit: AssetUnit,
    rating_events: Optional[Union[List[TelemetryLog], Session]] = None,
    session: Optional[Session] = None,
) -> List[TelemetryLog]:
    """Normalize optional rating events argument or load from session."""
    actual_events: Optional[List[TelemetryLog]] = None
    if isinstance(rating_events, Session):
        session = rating_events
        actual_events = None
    elif isinstance(rating_events, list):
        actual_events = rating_events

    if actual_events is None and session is not None and getattr(unit, "id", None) is not None:
        actual_events = list(
            session.exec(
                select(TelemetryLog).where(
                    TelemetryLog.unit_id == unit.id,
                    TelemetryLog.action == "rate",
                )
            ).all()
        )
    return actual_events or []


def is_unit_in_cooldown(unit: AssetUnit, now_utc: Optional[datetime] = None) -> bool:
    """检查资产是否处于显式冷却池中"""
    now = _to_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
    attrs = unit.dynamic_attributes or {}
    cooldown_until_str = attrs.get("cooldown_until")
    if not cooldown_until_str:
        return False
    try:
        cooldown_until = _to_utc(datetime.fromisoformat(cooldown_until_str))
        return now < cooldown_until
    except Exception:
        return False


def compute_effective_rating(
    unit: AssetUnit,
    rating_events: Optional[Union[List[TelemetryLog], Session]] = None,
    now_utc: Optional[datetime] = None,
    session: Optional[Session] = None,
) -> float:
    """
    计算基于多事件时序追加与时间衰减后的有效星级评分 (0.0 ~ 5.0, 保留 1 位小数)。
    每个打分事件按时间折旧加权：
      w_i = exp(-RATING_DECAY_LAMBDA * dt_days)
      R_effective = sum(w_i * score_i) / sum(w_i)
    若无历史打分事件，则返回 float(unit.rating or 0.0)。
    """
    now = _to_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
    actual_events = _resolve_rating_events(unit, rating_events=rating_events, session=session)
    valid_ratings = [e for e in actual_events if e.action == "rate" and e.score is not None and e.score > 0]
    if not valid_ratings:
        return round(float(unit.rating or 0.0), 1)

    weighted_sum = 0.0
    weight_total = 0.0
    for r in valid_ratings:
        dt_days = max(0.0, (now - _to_utc(r.created_at)).total_seconds() / 86400.0)
        w = math.exp(-RATING_DECAY_LAMBDA * dt_days)
        weighted_sum += float(r.score) * w
        weight_total += w

    if weight_total <= 0:
        return 0.0

    raw_rating = weighted_sum / weight_total
    return round(max(1.0, min(5.0, raw_rating)), 1)


def evaluate_composite_components(
    *,
    unit_id: Optional[int],
    rating: float,
    is_favorite: bool,
    view_count: int,
    total_dwell_seconds: float,
    duration_seconds: Optional[float] = None,
    last_viewed_at: Optional[datetime] = None,
    rating_events: Optional[List[TelemetryLog]] = None,
    in_cooldown: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Pure single-source composite preference breakdown used by unit scoring,
    transparency inspector, and series recommendation alike.
    Guarantees exact additive consistency between component totals and composite_score.
    """
    now = _to_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
    valid_ratings = [
        e for e in (rating_events or [])
        if e.action == "rate" and e.score is not None and e.score > 0
    ]

    weighted_sum = 0.0
    weight_total = 0.0
    rate_events_summary: List[Dict[str, Any]] = []
    for r in valid_ratings:
        dt_days = max(0.0, (now - _to_utc(r.created_at)).total_seconds() / 86400.0)
        decay_weight = math.exp(-RATING_DECAY_LAMBDA * dt_days)
        weighted_sum += float(r.score) * decay_weight
        weight_total += decay_weight
        rate_events_summary.append({
            "score": r.score,
            "days_ago": round(dt_days, 1),
            "weight": round(decay_weight, 2),
        })

    if valid_ratings and weight_total > 0:
        effective_rating = round(max(1.0, min(5.0, weighted_sum / weight_total)), 1)
    else:
        effective_rating = round(max(0.0, min(5.0, float(rating or 0.0))), 1)

    # 1. Explicit score (single base + favorite + bounded recency-weighted loyalty)
    explicit_base = round(effective_rating * EXPLICIT_RATING_WEIGHT, 2)
    fav_bonus = FAVORITE_BONUS if is_favorite else 0.0

    loyalty_count = min(MAX_LOYALTY_REPEATS, max(0, len(valid_ratings) - 1))
    mean_recency = (weight_total / len(valid_ratings)) if valid_ratings else 0.0
    loyalty_multiplier = 1.0 + LOYALTY_MULTIPLIER_BASE * loyalty_count * mean_recency
    loyalty_bonus = round(explicit_base * (loyalty_multiplier - 1.0), 2) if loyalty_count > 0 else 0.0
    explicit_total = round(explicit_base + fav_bonus + loyalty_bonus, 2)

    # 2. Implicit score (logarithmic replay + dwell + loop bonus)
    safe_views = max(0, int(view_count or 0))
    view_score = round(IMPLICIT_VIEW_WEIGHT * math.log(1.0 + safe_views), 2)

    safe_dwell = max(0.0, float(total_dwell_seconds or 0.0))
    dwell_score = round(IMPLICIT_DWELL_WEIGHT * math.log(1.0 + safe_dwell / 60.0), 2)

    loop_bonus = 0.0
    if (
        duration_seconds is not None
        and duration_seconds > LOOP_MIN_DURATION_SECONDS
        and safe_dwell >= duration_seconds * LOOP_DWELL_RATIO
    ):
        loop_bonus = LOOP_BONUS

    implicit_total = round(view_score + dwell_score + loop_bonus, 2)

    # 3. Fatigue damping
    fatigue_factor = 1.0
    is_fatigued = False
    if last_viewed_at is not None:
        last_dt_days = (now - _to_utc(last_viewed_at)).total_seconds() / 86400.0
        if last_dt_days < FATIGUE_WINDOW_DAYS and safe_views >= FATIGUE_MIN_VIEWS:
            fatigue_factor = FATIGUE_DAMPING_FACTOR
            is_fatigued = True

    composite_score = (
        0.0
        if in_cooldown
        else max(0.0, round((explicit_total + implicit_total) * fatigue_factor, 2))
    )

    return {
        "unit_id": unit_id,
        "effective_rating": effective_rating,
        "composite_score": composite_score,
        "is_in_cooldown": in_cooldown,
        "is_fatigued": is_fatigued,
        "fatigue_factor": fatigue_factor,
        "explicit": {
            "total": explicit_total,
            "effective_rating": effective_rating,
            "base_score": explicit_base,
            "is_favorite": bool(is_favorite),
            "favorite_bonus": fav_bonus,
            "rating_count": len(valid_ratings),
            "loyalty_multiplier": round(loyalty_multiplier, 4),
            "loyalty_bonus": loyalty_bonus,
            "history": rate_events_summary,
        },
        "implicit": {
            "total": implicit_total,
            "view_count": safe_views,
            "view_score": view_score,
            "dwell_seconds": round(safe_dwell, 1),
            "dwell_score": dwell_score,
            "loop_bonus": loop_bonus,
        },
    }


def evaluate_unit_score(
    unit: AssetUnit,
    rating_events: Optional[Union[List[TelemetryLog], Session]] = None,
    now_utc: Optional[datetime] = None,
    session: Optional[Session] = None,
) -> Dict[str, Any]:
    """Single source of truth for an AssetUnit's composite score and full breakdown."""
    now = _to_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
    actual_events = _resolve_rating_events(unit, rating_events=rating_events, session=session)
    return evaluate_composite_components(
        unit_id=unit.id,
        rating=float(unit.rating or 0.0),
        is_favorite=bool(unit.is_favorite),
        view_count=int(unit.view_count or 0),
        total_dwell_seconds=float(unit.total_dwell_seconds or 0.0),
        duration_seconds=unit.duration_seconds,
        last_viewed_at=unit.last_viewed_at,
        rating_events=actual_events,
        in_cooldown=is_unit_in_cooldown(unit, now),
        now_utc=now,
    )


def compute_unit_composite_score(
    unit: AssetUnit,
    rating_events: Optional[Union[List[TelemetryLog], Session]] = None,
    now_utc: Optional[datetime] = None,
    session: Optional[Session] = None,
) -> float:
    """
    计算单个资产单元的综合偏好复合得分 (Composite Score):
    S_composite = (S_explicit + S_implicit) * FatigueFactor
    """
    return evaluate_unit_score(
        unit,
        rating_events=rating_events,
        now_utc=now_utc,
        session=session,
    )["composite_score"]


def get_unit_score_breakdown(
    unit: AssetUnit,
    session: Session,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """返回单个资产单元的推荐算法得分细项分解 (与 compute_unit_composite_score 同源)"""
    return evaluate_unit_score(unit, session=session, now_utc=now_utc)


class TagAffinityProfile:
    """用户标签亲和度画像管理引擎 (IDF 加权、均值归约、环路安全、单位区间归一化)"""

    @classmethod
    def build_profile(cls, session: Session, now_utc: Optional[datetime] = None) -> Dict[int, float]:
        """
        基于全量历史资产的复合得分，计算有界、IDF 加权的标签亲和力权重向量 (值域 (0, 1])。
        支持防环路保护的父标签向上渗透。
        """
        now = _to_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
        ratings_all = session.exec(
            select(TelemetryLog).where(TelemetryLog.action == "rate")
        ).all()
        rating_events_map: Dict[int, List[TelemetryLog]] = {}
        for r in ratings_all:
            rating_events_map.setdefault(r.unit_id, []).append(r)

        active_unit_ids: Set[int] = set(rating_events_map.keys())
        active_units = session.exec(
            select(AssetUnit).where(
                (AssetUnit.rating > 0)
                | (AssetUnit.is_favorite == True)  # noqa: E712
                | (AssetUnit.view_count > 0)
                | (AssetUnit.total_dwell_seconds > 0)
            )
        ).all()
        for u in active_units:
            if u.id is not None:
                active_unit_ids.add(u.id)

        if not active_unit_ids:
            return {}

        units = session.exec(select(AssetUnit).where(AssetUnit.id.in_(active_unit_ids))).all()

        # 1. 计算每个活跃单元的复合偏好分
        unit_composite_scores: Dict[int, float] = {}
        for u in units:
            score = compute_unit_composite_score(
                u,
                rating_events=rating_events_map.get(u.id),
                now_utc=now,
            )
            if score > 0 and u.id is not None:
                unit_composite_scores[u.id] = score

        if not unit_composite_scores:
            return {}

        # 2. 预加载标签链接并统计文档频次 (DF) 用于 IDF 归一化
        links = session.exec(select(AssetUnitTagLink)).all()
        total_corpus_units = max(1, int(session.exec(select(func.count(AssetUnit.id))).one() or 1))
        tag_doc_units: Dict[int, Set[int]] = {}
        tag_weighted_sum: Dict[int, float] = {}
        tag_weight_total: Dict[int, float] = {}

        for lnk in links:
            tag_doc_units.setdefault(lnk.tag_id, set()).add(lnk.unit_id)
            u_score = unit_composite_scores.get(lnk.unit_id, 0.0)
            if u_score > 0:
                link_weight = (1.0 if lnk.is_primary_landing else 0.7) * max(0.0, float(lnk.confidence or 1.0))
                if link_weight > 0:
                    tag_weighted_sum[lnk.tag_id] = tag_weighted_sum.get(lnk.tag_id, 0.0) + (u_score * link_weight)
                    tag_weight_total[lnk.tag_id] = tag_weight_total.get(lnk.tag_id, 0.0) + link_weight

        if not tag_weighted_sum:
            return {}

        # 3. 语料规模无关的加权均值 * 平滑 IDF
        raw_tag_scores: Dict[int, float] = {}
        for tid, w_sum in tag_weighted_sum.items():
            w_tot = tag_weight_total.get(tid, 0.0)
            if w_tot <= 0:
                continue
            mean_score = w_sum / w_tot
            df = len(tag_doc_units.get(tid, ()))
            idf = math.log(1.0 + (total_corpus_units / (1.0 + df)))
            raw_tag_scores[tid] = mean_score * idf

        # 4. 标签层级继承向上渗透 (带 visited 防环路死循环守卫)
        all_tags = {t.id: t for t in session.exec(select(Tag)).all() if t.id is not None}
        propagated_scores = dict(raw_tag_scores)

        for tid, base_score in raw_tag_scores.items():
            curr_tag = all_tags.get(tid)
            decay = PARENT_PROPAGATION_DECAY
            visited: Set[int] = {tid}
            while curr_tag and curr_tag.parent_id and curr_tag.parent_id in all_tags:
                pid = curr_tag.parent_id
                if pid in visited:
                    break
                visited.add(pid)
                propagated_scores[pid] = propagated_scores.get(pid, 0.0) + (base_score * decay)
                decay *= PARENT_PROPAGATION_DECAY
                curr_tag = all_tags.get(pid)

        max_score = max(propagated_scores.values(), default=0.0)
        if max_score <= 0:
            return {}

        # 5. 严格归一化至 (0, 1] 区间，杜绝量纲爆炸
        return {
            tid: round(min(1.0, sc / max_score), 4)
            for tid, sc in propagated_scores.items()
            if sc > 0
        }

    @classmethod
    def compute_mean_tag_affinity(
        cls,
        unit_tag_ids: Set[int],
        affinity_profile: Dict[int, float],
    ) -> float:
        """Compute bounded mean affinity in [0.0, 1.0] across a unit's tag set."""
        if not unit_tag_ids or not affinity_profile:
            return 0.0
        total = sum(max(0.0, min(1.0, float(affinity_profile.get(tid, 0.0)))) for tid in unit_tag_ids)
        return max(0.0, min(1.0, total / len(unit_tag_ids)))

    @classmethod
    def calculate_resonance_from_metrics(
        cls,
        *,
        composite_score: float,
        view_count: int,
        tag_ids: Set[int],
        affinity_profile: Dict[int, float],
        in_cooldown: bool = False,
    ) -> float:
        """Pure unified resonance formula shared by both unit and series recommenders."""
        if in_cooldown:
            return 0.0

        mean_affinity = cls.compute_mean_tag_affinity(tag_ids, affinity_profile)
        affinity_component = mean_affinity * TAG_AFFINITY_SCALE

        discovery_bonus = 0.0
        if max(0, int(view_count or 0)) == 0 and mean_affinity > 0:
            discovery_bonus = DISCOVERY_BONUS_MAX * mean_affinity

        final_score = (
            (max(0.0, float(composite_score)) * RESONANCE_COMPOSITE_WEIGHT)
            + (affinity_component * RESONANCE_AFFINITY_WEIGHT)
            + discovery_bonus
        )
        return round(final_score, 2)

    @classmethod
    def calculate_resonance_score(
        cls,
        unit: AssetUnit,
        unit_tag_ids: Set[int],
        affinity_profile: Dict[int, float],
        unit_composite_score: float = 0.0,
        now_utc: Optional[datetime] = None,
    ) -> float:
        """
        计算资产的共鸣推荐得分 (Resonance Score):
        S_res = 0.4 * S_comp + 0.6 * (100 * mean_affinity) + 25 * mean_affinity * 1[views == 0]
        """
        return cls.calculate_resonance_from_metrics(
            composite_score=unit_composite_score,
            view_count=int(unit.view_count or 0),
            tag_ids=unit_tag_ids,
            affinity_profile=affinity_profile,
            in_cooldown=is_unit_in_cooldown(unit, now_utc=now_utc),
        )
