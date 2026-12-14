"""Declarative recommender plugin registry and built-in recommendation algorithms."""

import random
from typing import Any, Dict, List, Optional
from sqlmodel import Session, func, select

from app.models.entities import AssetUnit
from app.plugins.base import BaseRecommender
from app.plugins.resonance import ResonanceRecommender
from app.services.series_projection import (
    build_all_series_cards,
    get_collection_descendants,
    natural_sort_key,
)

__all__ = [
    "RECOMMENDERS",
    "DiscoverRecommender",
    "MemoryFlashbackRecommender",
    "AffinityRecommender",
    "ResonanceRecommender",
    "register_recommender",
    "get_recommender",
    "list_recommenders",
    "build_all_series_cards",
    "get_collection_descendants",
    "natural_sort_key",
]


def _apply_unit_filters(query, session: Session, context: Dict[str, Any]):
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

    return query


class DiscoverRecommender(BaseRecommender):
    name = "discover"
    display_name = "探索漫游"
    description = "随机探索媒体库，发现新鲜角落"

    def recommend(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AssetUnit]:
        query = _apply_unit_filters(select(AssetUnit), session, context)
        units = session.exec(query).all()
        if not units:
            return []

        shuffled = list(units)
        random.shuffle(shuffled)
        if limit and limit > 0:
            return shuffled[offset : offset + limit]
        return shuffled[offset:]

    def recommend_series(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        cards = build_all_series_cards(session, context)
        random.shuffle(cards)
        if limit and limit > 0:
            return cards[offset : offset + limit]
        return cards[offset:]


class MemoryFlashbackRecommender(BaseRecommender):
    name = "flashback"
    display_name = "时光倒流"
    description = "优先推荐很久未回顾、或浏览次数最少的记忆"

    def recommend(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AssetUnit]:
        query = _apply_unit_filters(select(AssetUnit), session, context)
        query = query.order_by(AssetUnit.view_count.asc(), AssetUnit.created_at.asc())
        if limit and limit > 0:
            query = query.offset(offset).limit(limit)
        elif offset > 0:
            query = query.offset(offset)
        return list(session.exec(query).all())

    def recommend_series(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        cards = build_all_series_cards(session, context)
        cards.sort(key=lambda c: (c.get("view_count", 0), c.get("created_at") or 0))
        if limit and limit > 0:
            return cards[offset : offset + limit]
        return cards[offset:]


class AffinityRecommender(BaseRecommender):
    name = "affinity"
    display_name = "猜你喜欢"
    description = "结合高评分(4~5星)、喜爱标记以及停留时长进行个性化加权"

    def recommend(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AssetUnit]:
        query = _apply_unit_filters(select(AssetUnit), session, context)
        query = query.order_by(
            AssetUnit.is_favorite.desc(),
            AssetUnit.rating.desc(),
            AssetUnit.total_dwell_seconds.desc(),
            func.random(),
        )
        if limit and limit > 0:
            query = query.offset(offset).limit(limit)
        elif offset > 0:
            query = query.offset(offset)
        return list(session.exec(query).all())

    def recommend_series(
        self,
        session: Session,
        context: Dict[str, Any],
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        cards = build_all_series_cards(session, context)
        cards.sort(
            key=lambda c: (
                1 if c.get("is_favorite") else 0,
                c.get("rating", 0),
                c.get("total_dwell_seconds", 0.0),
                c.get("view_count", 0),
            ),
            reverse=True,
        )
        if limit and limit > 0:
            return cards[offset : offset + limit]
        return cards[offset:]


RECOMMENDERS: Dict[str, BaseRecommender] = {}


def register_recommender(recommender: BaseRecommender) -> BaseRecommender:
    """Register a recommender plugin instance in the dynamic registry."""
    RECOMMENDERS[recommender.name] = recommender
    return recommender


for _builtin_recommender in (
    DiscoverRecommender(),
    ResonanceRecommender(),
    AffinityRecommender(),
    MemoryFlashbackRecommender(),
):
    register_recommender(_builtin_recommender)


def get_recommender(name: str = "discover") -> BaseRecommender:
    return RECOMMENDERS.get(name, RECOMMENDERS["discover"])


def list_recommenders() -> List[Dict[str, str]]:
    return [
        {
            "id": rec.name,
            "name": rec.name,
            "display_name": rec.display_name,
            "description": rec.description,
        }
        for rec in RECOMMENDERS.values()
    ]
