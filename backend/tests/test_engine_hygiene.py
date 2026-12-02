"""Regression tests for generic scanner, media processor, and tag organizer hygiene fixes."""

from datetime import datetime, timezone
import io
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from sqlmodel import Session, select

from app.core.db import engine
from app.core.user_rules import load_user_rules
from app.models.entities import AssetFile, AssetUnit, AssetUnitTagLink, Tag, TagClass
from app.services import media_processor
from app.services.scanner import scan_directory
from app.services.tag_organizer import reorganize_all_tags


def _make_colored_png_bytes(width: int, height: int, mode: str = "RGBA") -> bytes:
    """Create a non-binary-QR synthetic PNG image payload for artwork normalization tests."""
    img = Image.new(mode, (width, height))
    pixels = img.load()
    for y in range(height):
        for x in range(width):
            r = (x * 255) // max(width - 1, 1)
            g = (y * 255) // max(height - 1, 1)
            b = 128
            if mode == "RGBA":
                pixels[x, y] = (r, g, b, 200)
            else:
                pixels[x, y] = (r, g, b)
    if mode == "P":
        img = img.convert("P", palette=Image.Palette.ADAPTIVE)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_scanner_reloads_user_rules_on_each_scan(tmp_path: Path, monkeypatch):
    """scan_directory must call load_user_rules(force_reload=True) to pick up updated bucket rules."""
    rules_file = tmp_path / "custom_rules.json"
    rules_file.write_text(json.dumps({"container_bucket_dirs": []}), encoding="utf-8")
    monkeypatch.setenv("MUSEFLOW_USER_RULES", str(rules_file))

    # Prime the in-process cache with an empty bucket list
    cached = load_user_rules(force_reload=True)
    assert "mixed_bucket" not in cached.container_bucket_dirs

    # Update rules on disk WITHOUT manually reloading cache
    rules_file.write_text(
        json.dumps({"container_bucket_dirs": ["mixed_bucket"]}),
        encoding="utf-8",
    )

    # Create a mixed directory containing 1 video + 2 images
    media_root = tmp_path / "media_root"
    bucket_dir = media_root / "mixed_bucket"
    bucket_dir.mkdir(parents=True)
    (bucket_dir / "clip_01.mp4").write_bytes(b"fake-mp4")
    (bucket_dir / "photo_01.jpg").write_bytes(b"fake-jpg-1")
    (bucket_dir / "photo_02.jpg").write_bytes(b"fake-jpg-2")

    with Session(engine) as session:
        res = scan_directory(session, str(media_root))
        assert res["status"] == "success"
        # Because mixed_bucket was picked up via force_reload=True, the 2 images
        # must remain independent image units rather than being swallowed by clip_01.mp4.
        assert res["total_units"] == 3
        files = session.exec(
            select(AssetFile).where(AssetFile.file_path.startswith(str(bucket_dir)))
        ).all()
        unit_ids = {f.asset_unit_id for f in files}
        assert len(unit_ids) == 3


def test_extract_audio_artwork_converts_large_png_to_resized_jpeg(tmp_path: Path, monkeypatch):
    """extract_audio_artwork must convert large RGBA PNG embedded art to <=800px RGB JPEG."""
    large_rgba_png = _make_colored_png_bytes(1600, 1200, mode="RGBA")
    fake_audio = SimpleNamespace(
        tags={"APIC:Cover": SimpleNamespace(data=large_rgba_png)},
        pictures=[],
    )
    monkeypatch.setattr(media_processor, "MutagenFile", lambda _p: fake_audio)

    out_jpg = tmp_path / "thumb_audio.jpg"
    ok = media_processor.extract_audio_artwork(tmp_path / "sample.mp3", out_jpg)
    assert ok is True
    assert out_jpg.exists()

    raw_bytes = out_jpg.read_bytes()
    assert raw_bytes[:2] == b"\xff\xd8"  # Valid JPEG SOI magic bytes

    with Image.open(out_jpg) as saved:
        assert saved.format == "JPEG"
        assert saved.mode == "RGB"
        assert max(saved.size) <= 800
        assert saved.size == (800, 600)


def test_extract_audio_artwork_handles_corrupted_bytes_gracefully(tmp_path: Path, monkeypatch):
    """Corrupted artwork payloads must return False without creating a broken file."""
    fake_flac = SimpleNamespace(
        tags=None,
        pictures=[SimpleNamespace(data=b"not-a-valid-image-stream")],
    )
    monkeypatch.setattr(media_processor, "MutagenFile", lambda _p: fake_flac)

    out_jpg = tmp_path / "thumb_corrupt.jpg"
    ok = media_processor.extract_audio_artwork(tmp_path / "sample.flac", out_jpg)
    assert ok is False
    assert not out_jpg.exists()


def test_reorganize_promotes_primary_landing_when_missing(tmp_path: Path, monkeypatch):
    """Step 9 safeguard must promote the deepest surviving tag when SUM(is_primary_landing)=0."""
    empty_rules = tmp_path / "empty_rules.json"
    empty_rules.write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setenv("MUSEFLOW_USER_RULES", str(empty_rules))
    load_user_rules(force_reload=True)

    with Session(engine) as session:
        classes = {c.code: c for c in session.exec(select(TagClass)).all()}
        dom_cls = classes.get("domain") or TagClass(
            code="domain", display_name="Domain", is_required=True, is_projectable=True
        )
        cr_cls = classes.get("creator") or TagClass(
            code="creator", display_name="Creator", is_required=True, is_projectable=True
        )
        wf_cls = classes.get("workflow") or TagClass(
            code="workflow", display_name="Workflow", is_required=False, is_projectable=True
        )
        for c in (dom_cls, cr_cls, wf_cls):
            if c.id is None:
                session.add(c)
        session.commit()
        for c in (dom_cls, cr_cls, wf_cls):
            session.refresh(c)

        # Build a 2-level domain hierarchy: root -> child
        t_root = Tag(
            name="TestRootDomain",
            normalized_name="testrootdomain",
            tag_class_id=dom_cls.id,
            parent_id=None,
        )
        session.add(t_root)
        session.flush()
        t_child = Tag(
            name="TestLeafDomain",
            normalized_name="testleafdomain",
            tag_class_id=dom_cls.id,
            parent_id=t_root.id,
        )
        t_creator = Tag(
            name="TestStudioAlpha",
            normalized_name="teststudioalpha",
            tag_class_id=cr_cls.id,
            parent_id=None,
        )
        t_wf = Tag(
            name="TestArchived",
            normalized_name="testarchived",
            tag_class_id=wf_cls.id,
            parent_id=None,
        )
        session.add_all([t_child, t_creator, t_wf])
        session.flush()

        unit = AssetUnit(title="Primary Safeguard Test Unit", unit_type="audio")
        session.add(unit)
        session.flush()
        af = AssetFile(
            file_path=str(tmp_path / "Primary Safeguard Test Unit.mp3"),
            file_name="Primary Safeguard Test Unit.mp3",
            extension=".mp3",
            mime_type="audio/mpeg",
            file_size=1024,
            modified_at=datetime.now(timezone.utc),
            asset_unit_id=unit.id,
            role="primary",
        )
        session.add(af)

        # Attach tags across domain (both root & child), creator, and workflow — all with is_primary_landing=False
        session.add_all([
            AssetUnitTagLink(unit_id=unit.id, tag_id=t_root.id, is_primary_landing=False, confidence=1.0),
            AssetUnitTagLink(unit_id=unit.id, tag_id=t_child.id, is_primary_landing=False, confidence=0.9),
            AssetUnitTagLink(unit_id=unit.id, tag_id=t_creator.id, is_primary_landing=False, confidence=1.0),
            AssetUnitTagLink(unit_id=unit.id, tag_id=t_wf.id, is_primary_landing=False, confidence=1.0),
        ])
        session.commit()

        reorganize_all_tags(session)

        links = session.exec(
            select(AssetUnitTagLink).where(AssetUnitTagLink.unit_id == unit.id)
        ).all()
        by_tag_id = {lnk.tag_id: lnk for lnk in links}

        # Domain must promote the deeper child tag (t_child), NOT t_root
        assert by_tag_id[t_child.id].is_primary_landing is True
        assert by_tag_id[t_root.id].is_primary_landing is False
        # Creator and workflow must also be promoted to primary
        assert by_tag_id[t_creator.id].is_primary_landing is True
        assert by_tag_id[t_wf.id].is_primary_landing is True
