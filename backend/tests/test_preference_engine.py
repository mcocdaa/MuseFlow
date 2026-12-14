import pytest
from datetime import datetime, timezone, timedelta
from sqlmodel import Session, select
from fastapi.testclient import TestClient

from app.main import app
from app.core.db import engine
from app.models.entities import AssetUnit, AssetFile, TelemetryLog, Tag, TagClass, AssetUnitTagLink, Collection
from app.services.preference_engine import (
    is_unit_in_cooldown,
    compute_unit_composite_score,
    evaluate_unit_score,
    get_unit_score_breakdown,
    TagAffinityProfile,
)
from app.plugins.registry import get_recommender


@pytest.fixture
def test_session():
    with Session(engine) as session:
        yield session


def test_cooldown_check():
    now = datetime.now(timezone.utc)
    unit_none = AssetUnit(title="No Cooldown", unit_type="audio")
    assert not is_unit_in_cooldown(unit_none, now)

    future = (now + timedelta(days=7)).isoformat()
    unit_future = AssetUnit(title="Active Cooldown", unit_type="audio", dynamic_attributes={"cooldown_until": future})
    assert is_unit_in_cooldown(unit_future, now)

    past = (now - timedelta(days=1)).isoformat()
    unit_past = AssetUnit(title="Expired Cooldown", unit_type="audio", dynamic_attributes={"cooldown_until": past})
    assert not is_unit_in_cooldown(unit_past, now)


def test_composite_score_base_and_implicit():
    now = datetime.now(timezone.utc)
    # Unit with 5 stars, favorite, 10 views, 300 seconds dwell
    unit = AssetUnit(
        title="Favorite Masterpiece",
        unit_type="audio",
        rating=5,
        is_favorite=True,
        view_count=10,
        total_dwell_seconds=300.0,
    )
    score = compute_unit_composite_score(unit, now_utc=now)
    # Explicit: 5 * 10 = 50 + 30 (favorite) = 80
    # Implicit: 8 * ln(11) + 6 * ln(1 + 5) > 0
    assert score > 80.0

    # Cooled down unit must return 0.0
    unit.dynamic_attributes = {"cooldown_until": (now + timedelta(days=3)).isoformat()}
    assert compute_unit_composite_score(unit, now_utc=now) == 0.0


def test_multi_event_rating_loyalty():
    now = datetime.now(timezone.utc)
    unit = AssetUnit(title="Loyal Unit", unit_type="audio", rating=5)

    # Single rating event today
    events_1 = [
        TelemetryLog(unit_id=1, action="rate", score=5.0, created_at=now)
    ]
    score_1 = compute_unit_composite_score(unit, rating_events=events_1, now_utc=now)

    # 3 repeated 5-star ratings (demonstrating sustained replay enthusiasm)
    events_3 = [
        TelemetryLog(unit_id=1, action="rate", score=5.0, created_at=now),
        TelemetryLog(unit_id=1, action="rate", score=5.0, created_at=now - timedelta(days=2)),
        TelemetryLog(unit_id=1, action="rate", score=5.0, created_at=now - timedelta(days=5)),
    ]
    score_3 = compute_unit_composite_score(unit, rating_events=events_3, now_utc=now)

    # Repeated ratings must reinforce score via loyalty factor
    assert score_3 > score_1


def test_tag_affinity_propagation_and_resonance(test_session: Session):
    # Setup test TagClass and hierarchical Tags:
    # 题材流派 (domain) -> 音乐 (root) -> 古典音乐 (child) -> 交响乐 (grandchild)
    t_class = TagClass(code="test_domain", display_name="测试流派")
    test_session.add(t_class)
    test_session.commit()
    test_session.refresh(t_class)

    t_root = Tag(name="测试音乐根", normalized_name="测试音乐根", tag_class_id=t_class.id)
    test_session.add(t_root)
    test_session.commit()
    test_session.refresh(t_root)

    t_child = Tag(name="测试古典音乐", normalized_name="测试古典音乐", tag_class_id=t_class.id, parent_id=t_root.id)
    test_session.add(t_child)
    test_session.commit()
    test_session.refresh(t_child)

    t_grand = Tag(name="测试交响乐", normalized_name="测试交响乐", tag_class_id=t_class.id, parent_id=t_child.id)
    test_session.add(t_grand)
    test_session.commit()
    test_session.refresh(t_grand)

    # Create a unit tagged with grandchild
    u1 = AssetUnit(title="高分交响神作", unit_type="audio", rating=5, is_favorite=True)
    test_session.add(u1)
    test_session.commit()
    test_session.refresh(u1)

    link = AssetUnitTagLink(unit_id=u1.id, tag_id=t_grand.id, is_primary_landing=False)
    test_session.add(link)
    test_session.commit()

    # Build profile
    profile = TagAffinityProfile.build_profile(test_session)
    assert t_grand.id in profile
    # Grandparent and parent must receive propagated affinity
    assert t_child.id in profile
    assert t_root.id in profile
    assert profile[t_child.id] > 0
    assert profile[t_root.id] > 0

    # Unplayed candidate unit with matching tag should get discovery bonus
    u_fresh = AssetUnit(title="未听过的音乐新品", unit_type="audio", view_count=0, rating=0)
    score_fresh = TagAffinityProfile.calculate_resonance_score(
        u_fresh,
        unit_tag_ids={t_grand.id},
        affinity_profile=profile,
        unit_composite_score=0.0
    )
    # Must be boosted by unplayed discovery bonus
    assert score_fresh > 0


def test_api_rate_and_cooldown_integration(test_session: Session):
    client = TestClient(app)

    # Create test unit
    unit = AssetUnit(title="API测试音频", unit_type="audio", rating=0)
    test_session.add(unit)
    test_session.commit()
    test_session.refresh(unit)

    # 1. Rate asset via API
    res_rate = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 5, "notes": "极品好物"})
    assert res_rate.status_code == 200
    assert res_rate.json()["rating"] == 5

    # Verify telemetry log recorded
    logs = test_session.exec(select(TelemetryLog).where(TelemetryLog.unit_id == unit.id, TelemetryLog.action == "rate")).all()
    assert len(logs) >= 1
    assert logs[0].score == 5.0
    assert logs[0].context_metadata.get("notes") == "极品好物"

    # 2. Cooldown asset via API
    res_cool = client.post(f"/api/assets/{unit.id}/cooldown", json={"days": 14, "reason": "暂时听腻"})
    assert res_cool.status_code == 200
    assert "cooldown_until" in res_cool.json()["dynamic_attributes"]

    test_session.refresh(unit)
    assert is_unit_in_cooldown(unit)

    # 3. Test Resonance recommender execution excludes cooled-down units
    recommender = get_recommender("resonance")
    assert recommender is not None
    feed = recommender.recommend(test_session, {"category": "all"})
    feed_ids = [u.id for u in feed]
    assert unit.id not in feed_ids


def test_repeated_rating_decimals_and_stats(test_session: Session):
    client = TestClient(app)

    unit = AssetUnit(title="多次打分测试音频", unit_type="audio", rating=0.0)
    test_session.add(unit)
    test_session.commit()
    test_session.refresh(unit)

    # 1st rating: 3
    r1 = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 3})
    assert r1.status_code == 200
    assert r1.json()["rating"] == 3.0

    # 2nd rating: 4 -> average is (3 + 4) / 2 = 3.5
    r2 = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 4})
    assert r2.status_code == 200
    assert r2.json()["rating"] == 3.5

    # 3rd rating: 3 -> average is (3 + 4 + 3) / 3 = 3.3
    r3 = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 3})
    assert r3.status_code == 200
    assert r3.json()["rating"] == 3.3

    # 4th rating: 4 -> average is (3 + 4 + 3 + 4) / 4 = 3.5
    r4 = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 4})
    assert r4.status_code == 200
    assert r4.json()["rating"] == 3.5

    # 5th rating: 5 -> average is (3 + 4 + 3 + 4 + 5) / 5 = 3.8
    r5 = client.post(f"/api/assets/{unit.id}/rate", json={"rating": 5})
    assert r5.status_code == 200
    assert r5.json()["rating"] == 3.8

    # Query algorithm stats breakdown
    stats_res = client.get(f"/api/assets/{unit.id}/algorithm_stats")
    assert stats_res.status_code == 200
    data = stats_res.json()
    assert data["effective_rating"] == 3.8
    assert data["explicit"]["rating_count"] == 5
    assert data["explicit"]["loyalty_multiplier"] > 1.0
    assert data["composite_score"] > 0.0
    # Score breakdown must equal compute_unit_composite_score with zero drift
    assert data["composite_score"] == compute_unit_composite_score(unit, session=test_session)


def test_composite_score_equals_breakdown_sum_exactly(test_session: Session):
    """Single-source invariant: compute_unit_composite_score and get_unit_score_breakdown never diverge."""
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

    # Case 1: Single 5-star rating today must score exactly 50.0 (no double-counting!)
    u_single = AssetUnit(title="Single 5-Star", unit_type="audio", rating=5.0)
    test_session.add(u_single)
    test_session.commit()
    test_session.refresh(u_single)
    test_session.add(TelemetryLog(unit_id=u_single.id, action="rate", score=5.0, created_at=now))
    test_session.commit()

    bd_single = get_unit_score_breakdown(u_single, test_session, now_utc=now)
    comp_single = compute_unit_composite_score(u_single, session=test_session, now_utc=now)
    assert comp_single == 50.0
    assert bd_single["composite_score"] == 50.0
    assert bd_single["explicit"]["base_score"] == 50.0
    assert bd_single["explicit"]["loyalty_bonus"] == 0.0
    assert bd_single["explicit"]["total"] == 50.0

    # Case 2: Rich unit with favorite, repeat ratings, views, dwell, loop bonus, and fatigue
    u_rich = AssetUnit(
        title="Rich Fatigued Unit",
        unit_type="audio",
        rating=4.5,
        is_favorite=True,
        view_count=8,
        total_dwell_seconds=450.0,
        duration_seconds=180.0,
        last_viewed_at=now - timedelta(hours=6),
    )
    test_session.add(u_rich)
    test_session.commit()
    test_session.refresh(u_rich)
    for days_ago, sc in [(0, 5.0), (2, 4.0), (10, 5.0)]:
        test_session.add(
            TelemetryLog(unit_id=u_rich.id, action="rate", score=sc, created_at=now - timedelta(days=days_ago))
        )
    test_session.commit()

    bd = get_unit_score_breakdown(u_rich, test_session, now_utc=now)
    comp = compute_unit_composite_score(u_rich, session=test_session, now_utc=now)
    assert comp == bd["composite_score"]
    assert bd["is_fatigued"] is True
    assert bd["fatigue_factor"] == 0.4
    assert bd["explicit"]["total"] == round(
        bd["explicit"]["base_score"] + bd["explicit"]["favorite_bonus"] + bd["explicit"]["loyalty_bonus"], 2
    )
    assert bd["implicit"]["total"] == round(
        bd["implicit"]["view_score"] + bd["implicit"]["dwell_score"] + bd["implicit"]["loop_bonus"], 2
    )
    assert bd["composite_score"] == round(
        (bd["explicit"]["total"] + bd["implicit"]["total"]) * bd["fatigue_factor"], 2
    )


def test_repeated_low_ratings_bounded_below_five_star_favorite():
    """Rating 1-star 20 times must NEVER beat a single 5-star favorite."""
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    u_spam = AssetUnit(title="20x 1-Star", unit_type="audio", rating=1.0)
    spam_events = [TelemetryLog(unit_id=1, action="rate", score=1.0, created_at=now) for _ in range(20)]

    u_fav = AssetUnit(title="1x 5-Star Fav", unit_type="audio", rating=5.0, is_favorite=True)
    fav_events = [TelemetryLog(unit_id=2, action="rate", score=5.0, created_at=now)]

    score_spam = compute_unit_composite_score(u_spam, rating_events=spam_events, now_utc=now)
    score_fav = compute_unit_composite_score(u_fav, rating_events=fav_events, now_utc=now)
    assert score_spam <= 17.5
    assert score_fav == 80.0
    assert score_spam < score_fav


def test_tz_naive_sqlite_datetimes_never_raise_typeerror():
    """Naive datetimes returned by SQLite must subtract cleanly against tz-aware UTC `now`."""
    now_aware = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    naive_past = datetime(2026, 5, 31, 12, 0, 0)  # tzinfo is None

    unit = AssetUnit(
        title="Naive Datetime Unit",
        unit_type="audio",
        rating=4.0,
        view_count=6,
        total_dwell_seconds=120.0,
        last_viewed_at=naive_past,
        dynamic_attributes={"cooldown_until": "2026-05-01T00:00:00"},
    )
    events = [TelemetryLog(unit_id=99, action="rate", score=4.0, created_at=naive_past)]

    bd = evaluate_unit_score(unit, rating_events=events, now_utc=now_aware)
    assert bd["is_fatigued"] is True
    assert bd["is_in_cooldown"] is False
    assert bd["composite_score"] > 0.0
    assert bd["composite_score"] == compute_unit_composite_score(unit, rating_events=events, now_utc=now_aware)


def test_tag_affinity_bounded_idf_and_parent_cycle_safe():
    """TagAffinityProfile stays strictly in (0, 1], resists corpus/tag-count explosion, and terminates on cycles."""
    from sqlmodel import SQLModel, create_engine

    mem_engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(mem_engine)
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

    with Session(mem_engine) as s:
        tc = TagClass(code="domain", display_name="Domain")
        s.add(tc)
        s.commit()
        s.refresh(tc)

        # Create a 2-node parent cycle: cyc_a <-> cyc_b plus a self-loop cyc_self -> cyc_self
        cyc_a = Tag(name="CycleA", normalized_name="cyclea", tag_class_id=tc.id)
        cyc_b = Tag(name="CycleB", normalized_name="cycleb", tag_class_id=tc.id)
        cyc_self = Tag(name="CycleSelf", normalized_name="cycleself", tag_class_id=tc.id)
        common_tag = Tag(name="CommonGeneric", normalized_name="commongeneric", tag_class_id=tc.id)
        rare_tag = Tag(name="RareGem", normalized_name="raregem", tag_class_id=tc.id)
        s.add_all([cyc_a, cyc_b, cyc_self, common_tag, rare_tag])
        s.commit()
        for t in (cyc_a, cyc_b, cyc_self, common_tag, rare_tag):
            s.refresh(t)

        cyc_a.parent_id = cyc_b.id
        cyc_b.parent_id = cyc_a.id
        cyc_self.parent_id = cyc_self.id
        s.add_all([cyc_a, cyc_b, cyc_self])
        s.commit()

        # 50 units tagged with CommonGeneric, 1 unit with RareGem, 1 unit with CycleA + CycleSelf
        for i in range(50):
            u = AssetUnit(title=f"Common_{i}", unit_type="audio", rating=5.0)
            s.add(u)
            s.flush()
            s.add(AssetUnitTagLink(unit_id=u.id, tag_id=common_tag.id, is_primary_landing=True))

        u_rare = AssetUnit(title="RareWork", unit_type="audio", rating=5.0)
        u_cyc = AssetUnit(title="CyclicWork", unit_type="audio", rating=5.0)
        s.add_all([u_rare, u_cyc])
        s.flush()
        s.add(AssetUnitTagLink(unit_id=u_rare.id, tag_id=rare_tag.id, is_primary_landing=True))
        s.add(AssetUnitTagLink(unit_id=u_cyc.id, tag_id=cyc_a.id, is_primary_landing=True))
        s.add(AssetUnitTagLink(unit_id=u_cyc.id, tag_id=cyc_self.id, is_primary_landing=False))
        s.commit()

        # Must terminate cleanly without infinite loop and normalize every affinity into (0, 1]
        profile = TagAffinityProfile.build_profile(s, now_utc=now)
        assert profile
        assert all(0.0 < v <= 1.0 for v in profile.values())
        # Rare high-rated tag must outweigh ubiquitous generic tag via IDF
        assert profile[rare_tag.id] > profile[common_tag.id]

        # Anti-tag-spam: attaching 20 tags cannot exceed bounded resonance scale
        u_focused = AssetUnit(title="Focused", unit_type="audio", view_count=0)
        u_spammed = AssetUnit(title="Spammed", unit_type="audio", view_count=0)
        res_focused = TagAffinityProfile.calculate_resonance_score(
            u_focused, {rare_tag.id}, profile, unit_composite_score=0.0, now_utc=now
        )
        res_spammed = TagAffinityProfile.calculate_resonance_score(
            u_spammed,
            {rare_tag.id, common_tag.id, 9991, 9992, 9993, 9994, 9995},
            profile,
            unit_composite_score=0.0,
            now_utc=now,
        )
        assert 0.0 < res_focused <= 85.0
        assert res_spammed < res_focused


def test_config_env_defaults_and_cors_security(monkeypatch):
    """Verify config env parsing (MAX_DWELL_SECONDS, default 127.0.0.1) and CORS invariant."""
    import importlib
    from app.core import config as cfg
    from app.main import app as fastapi_app
    from fastapi.middleware.cors import CORSMiddleware

    assert cfg.SERVER_PORT == 8765
    # Verify running app CORSMiddleware never combines wildcard origins with credentials
    cors_mw = next(m for m in fastapi_app.user_middleware if m.cls is CORSMiddleware)
    origins = cors_mw.kwargs.get("allow_origins", [])
    creds = cors_mw.kwargs.get("allow_credentials", False)
    assert not ("*" in origins and creds is True)

    monkeypatch.setenv("MUSEFLOW_SKIP_DOTENV", "1")
    monkeypatch.delenv("MUSEFLOW_HOST", raising=False)
    monkeypatch.setenv("MAX_DWELL_SECONDS", "240.5")
    monkeypatch.setenv("MUSEFLOW_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:8765")
    reloaded = importlib.reload(cfg)
    try:
        assert reloaded.SERVER_HOST == "127.0.0.1"
        assert reloaded.MAX_DWELL_SECONDS == 240.5
        assert reloaded.CORS_ORIGINS == ["http://127.0.0.1:5173", "http://localhost:8765"]
    finally:
        monkeypatch.delenv("MAX_DWELL_SECONDS", raising=False)
        monkeypatch.delenv("MUSEFLOW_CORS_ORIGINS", raising=False)
        importlib.reload(cfg)
