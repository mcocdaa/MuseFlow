import random
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set
from sqlmodel import Session, select
from app.models.entities import AssetUnit, AssetUnitTagLink, TelemetryLog
from app.plugins.base import BaseRecommender
from app.services.preference_engine import (
    TagAffinityProfile,
    compute_unit_composite_score,
    evaluate_composite_components,
    is_unit_in_cooldown,
)


class ResonanceRecommender(BaseRecommender):
    name = "resonance"
    display_name = "灵眸共鸣"
    description = "基于多次打分复合偏好、标签亲和力扩散与疲劳度冷却的深度智能共鸣推荐"

    def recommend(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AssetUnit]:
        from app.plugins.registry import get_collection_descendants

        now = datetime.now(timezone.utc)
        query = select(AssetUnit)
        unit_type = context.get("unit_type")
        if unit_type:
            if unit_type == "video":
                query = query.where(AssetUnit.unit_type.in_(["video", "bundle"]))
            else:
                query = query.where(AssetUnit.unit_type == unit_type)

        collection_id = context.get("collection_id")
        if collection_id:
            descendants = get_collection_descendants(session, collection_id)
            query = query.where(AssetUnit.collection_id.in_(descendants))

        search_q = context.get("search")
        if search_q:
            query = query.where(AssetUnit.title.ilike(f"%{search_q}%"))

        units = session.exec(query).all()
        if not units:
            return []

        affinity_profile = TagAffinityProfile.build_profile(session, now_utc=now)

        unit_tags_map: Dict[int, Set[int]] = {}
        for row in session.exec(select(AssetUnitTagLink.unit_id, AssetUnitTagLink.tag_id)).all():
            unit_tags_map.setdefault(row[0], set()).add(row[1])

        ratings_all = session.exec(
            select(TelemetryLog).where(TelemetryLog.action == "rate")
        ).all()
        rating_events_map: Dict[int, List[TelemetryLog]] = {}
        for r in ratings_all:
            rating_events_map.setdefault(r.unit_id, []).append(r)

        scored_units = []
        for u in units:
            if is_unit_in_cooldown(u, now_utc=now):
                continue
            u_comp = compute_unit_composite_score(
                u,
                rating_events=rating_events_map.get(u.id),
                now_utc=now,
            )
            u_tags = unit_tags_map.get(u.id, set())
            resonance_score = TagAffinityProfile.calculate_resonance_score(
                u,
                u_tags,
                affinity_profile,
                unit_composite_score=u_comp,
                now_utc=now,
            )
            jitter = random.uniform(0.0, 0.5)
            scored_units.append((resonance_score + jitter, u))

        scored_units.sort(key=lambda x: x[0], reverse=True)
        sorted_units = [item[1] for item in scored_units]

        if limit and limit > 0:
            return sorted_units[offset : offset + limit]
        return sorted_units[offset:]

    def recommend_series(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        from app.plugins.registry import build_all_series_cards

        now = datetime.now(timezone.utc)
        cards = build_all_series_cards(session, context)
        if not cards:
            return []

        affinity_profile = TagAffinityProfile.build_profile(session, now_utc=now)

        rep_ids = [
            rid
            for rid in (c.get("representative_unit_id") or c.get("id") for c in cards)
            if rid is not None
        ]
        rep_units_map = (
            {u.id: u for u in session.exec(select(AssetUnit).where(AssetUnit.id.in_(rep_ids))).all()}
            if rep_ids
            else {}
        )
        ratings_all = (
            session.exec(
                select(TelemetryLog).where(
                    TelemetryLog.action == "rate",
                    TelemetryLog.unit_id.in_(rep_ids),
                )
            ).all()
            if rep_ids
            else []
        )
        rating_events_map: Dict[int, List[TelemetryLog]] = {}
        for r in ratings_all:
            rating_events_map.setdefault(r.unit_id, []).append(r)

        scored_cards = []
        for c in cards:
            rep_id = c.get("representative_unit_id") or c.get("id")
            rep_unit = rep_units_map.get(rep_id)
            if rep_unit and is_unit_in_cooldown(rep_unit, now_utc=now):
                continue

            # Unified single-source composite + resonance scoring (identical math to unit scoring)
            comp_breakdown = evaluate_composite_components(
                unit_id=rep_id,
                rating=float(c.get("rating") or 0.0),
                is_favorite=bool(c.get("is_favorite")),
                view_count=int(c.get("view_count") or 0),
                total_dwell_seconds=float(c.get("total_dwell_seconds") or 0.0),
                duration_seconds=c.get("duration_seconds"),
                last_viewed_at=rep_unit.last_viewed_at if rep_unit else None,
                rating_events=rating_events_map.get(rep_id),
                in_cooldown=False,
                now_utc=now,
            )
            card_tags = c.get("tags") or []
            card_tag_ids = {t["id"] for t in card_tags if "id" in t}
            series_resonance = TagAffinityProfile.calculate_resonance_from_metrics(
                composite_score=comp_breakdown["composite_score"],
                view_count=int(c.get("view_count") or 0),
                tag_ids=card_tag_ids,
                affinity_profile=affinity_profile,
                in_cooldown=False,
            )
            jitter = random.uniform(0.0, 0.5)
            c["composite_score"] = comp_breakdown["composite_score"]
            c["resonance_score"] = series_resonance
            scored_cards.append((series_resonance + jitter, c))

        scored_cards.sort(key=lambda x: x[0], reverse=True)
        sorted_cards = [item[1] for item in scored_cards]

        if limit and limit > 0:
            return sorted_cards[offset : offset + limit]
        return sorted_cards[offset:]
