"""
MuseFlow (灵眸流) — 通用标签类组织与分类层级管理器 (Tag Organizer & Hierarchy Manager)

核心设计：
1. 面向对象 4 大通用核心元类 (TagClass)：
   - media_kind (媒体形态): 音频、视频、图片、复合媒体
   - domain (题材流派): 题材/流派/分类，支持多级树形继承与动态挂载
   - creator (创作者/出品方): 创作者、艺术家、工作室
   - workflow (状态分流): 待整理、已归档（其余工作流状态由 user_rules.json 注入）
2. 零侵入与通用性：核心代码不硬编码任何垂直领域词表、作品编号正则或特定创作者别名，统一由外部 `user_rules.json` 驱动。
3. 跨元类同名消歧：支持同一名称在正交元类间独立共存，互不覆盖。
4. 缓存元数据无损对齐：自动映射外部插件缓存元数据。
5. 跨语言同义词归一化与分类树分层重组：自动合并多语言同义标签并写入 TagAlias。
6. 方案 A 物理落点锚点唯一性与缓存失效维护。
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy import text
from sqlmodel import Session, select, func

from app.core.config import COVER_CACHE_DIR
from app.models.entities import AssetFile, AssetUnit, AssetUnitTagLink, Collection, Tag, TagClass, TagAlias
from app.services.tag_service import TagHierarchyCacheManager, normalize_tag_name
from app.services.catalog_importer import fetch_and_cache_catalog_meta
from app.services.reverse_tagger import get_or_create_tag_fast, is_valid_creator_candidate
from app.core.user_rules import (
    UserRules,
    apply_contributor_cleaning,
    apply_creator_cleaning,
    apply_domain_cleaning,
    extract_catalog_id,
    find_all_catalog_ids,
    load_user_rules,
)

logger = logging.getLogger("museflow.tag_organizer")


def assign_link_fast(
    session: Session,
    existing_links: Set[Tuple[int, int]],
    new_links: List[AssetUnitTagLink],
    unit_id: int,
    tag_id: int,
    is_primary: bool = False,
    confidence: float = 1.0,
) -> None:
    if (unit_id, tag_id) in existing_links:
        return
    link = AssetUnitTagLink(
        unit_id=unit_id,
        tag_id=tag_id,
        is_primary_landing=is_primary,
        confidence=confidence,
    )
    new_links.append(link)
    existing_links.add((unit_id, tag_id))


def ensure_all_classes_and_tags(session: Session, user_rules: Optional[UserRules] = None) -> Dict[str, TagClass]:
    """初始化并对齐通用核心元类 (TagClass)，仅在 user_rules 声明时按需扩展领域元类"""
    if user_rules is None:
        user_rules = load_user_rules()

    classes = session.exec(select(TagClass)).all()
    class_map = {c.code: c for c in classes}

    core_defs = [
        ("media_kind", "媒体形态", "film", "#3b82f6", False),
        ("domain", "核心题材", "sparkles", "#8b5cf6", True),
        ("creator", "创作者", "users", "#a855f7", True),
        ("workflow", "状态分流", "git-branch", "#10b981", False),
    ]
    core_codes = {d[0] for d in core_defs}

    needed_custom_codes = (
        set(user_rules.class_reassignments.keys())
        | set(user_rules.class_hierarchies.keys())
        | set(user_rules.facet_aliases.keys())
    )
    if user_rules.contributor_class_code:
        needed_custom_codes.add(user_rules.contributor_class_code)
    if user_rules.spec_keyword_rules:
        needed_custom_codes.add("spec")

    for code, dname, icon, color, is_req in core_defs:
        if code not in class_map:
            tc = TagClass(
                code=code,
                display_name=dname,
                icon=icon,
                color=color,
                is_required=is_req,
                is_projectable=True,
            )
            session.add(tc)
            session.commit()
            session.refresh(tc)
            class_map[code] = tc

    for custom_code in sorted(needed_custom_codes - core_codes):
        if custom_code not in class_map:
            tc = TagClass(
                code=custom_code,
                display_name=custom_code.replace("_", " ").title(),
                icon="tag",
                color="#6366f1",
                is_required=False,
                is_projectable=True,
            )
            session.add(tc)
            session.commit()
            session.refresh(tc)
            class_map[custom_code] = tc

    return class_map


def _merge_alias_map_in_class(
    session: Session,
    alias_map: Dict[str, str],
    class_id: int,
    tag_by_norm: Dict[str, Tag],
    existing_links: Set[Tuple[int, int]],
) -> int:
    """
    在指定 TagClass 内将 alias_map 中的别名标签安全合并至标准主标签，并写入 TagAlias。
    """
    if not alias_map or not class_id:
        return 0

    merged_count = 0
    class_tags = session.exec(select(Tag).where(Tag.tag_class_id == class_id)).all()
    tag_by_name = {t.name: t for t in class_tags}
    tag_by_lower = {t.name.lower(): t for t in class_tags}

    for alias, canonical_name in alias_map.items():
        if alias == canonical_name:
            continue
        alias_tag = tag_by_name.get(alias) or tag_by_lower.get(alias.lower())
        if not alias_tag or alias_tag.name == canonical_name:
            continue
        canon_tag = tag_by_name.get(canonical_name) or tag_by_lower.get(canonical_name.lower())
        if not canon_tag:
            canon_tag = get_or_create_tag_fast(
                session, tag_by_norm, canonical_name, class_id, parent_id=alias_tag.parent_id
            )
            if canon_tag:
                tag_by_name[canonical_name] = canon_tag
                tag_by_lower[canonical_name.lower()] = canon_tag

        if canon_tag and canon_tag.id != alias_tag.id:
            alias_links = session.exec(
                select(AssetUnitTagLink).where(AssetUnitTagLink.tag_id == alias_tag.id)
            ).all()
            for al in alias_links:
                if (al.unit_id, canon_tag.id) not in existing_links:
                    session.add(
                        AssetUnitTagLink(
                            unit_id=al.unit_id,
                            tag_id=canon_tag.id,
                            is_primary_landing=al.is_primary_landing,
                            confidence=al.confidence,
                        )
                    )
                    existing_links.add((al.unit_id, canon_tag.id))
                session.delete(al)
                existing_links.discard((al.unit_id, alias_tag.id))

            # 将子标签过继给标准标签
            children = session.exec(select(Tag).where(Tag.parent_id == alias_tag.id)).all()
            for ch in children:
                if ch.id != canon_tag.id:
                    ch.parent_id = canon_tag.id
                else:
                    ch.parent_id = None
                session.add(ch)

            existing_alias = session.exec(
                select(TagAlias).where(TagAlias.alias_name == alias_tag.name, TagAlias.tag_id == canon_tag.id)
            ).first()
            if not existing_alias:
                session.add(
                    TagAlias(
                        tag_id=canon_tag.id,
                        alias_name=alias_tag.name,
                        normalized_alias=alias_tag.name.lower(),
                        language="ja" if re.search(r"[\u3040-\u30ff]", alias_tag.name) else "zh",
                    )
                )

            session.flush()
            session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": alias_tag.id})
            session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": alias_tag.id})
            session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": alias_tag.id})
            tag_by_name.pop(alias_tag.name, None)
            tag_by_lower.pop(alias_tag.name.lower(), None)
            merged_count += 1

    session.flush()
    return merged_count


def _load_catalog_cache_with_title_index() -> Tuple[Dict[str, Dict[str, Any]], List[Tuple[str, str]]]:
    """加载全部缓存的作品 JSON 元数据，并构建标题特征索引（用于修复缺失编号目录）"""
    meta_by_code: Dict[str, Dict[str, Any]] = {}
    title_index: List[Tuple[str, str]] = []
    if not COVER_CACHE_DIR.exists():
        return meta_by_code, title_index

    for p in COVER_CACHE_DIR.glob("*.json"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            wcode = p.stem.upper()
            meta_by_code[wcode] = data
            t = (data.get("title") or "").strip()
            if len(t) >= 8:
                # 归一化空白与引号以支持模糊子串匹配
                t_norm = re.sub(r"[\s'\"”’“‘「」『』≪≫《》～~]", "", t)
                if len(t_norm) >= 8:
                    title_index.append((t_norm, wcode))
        except Exception:
            continue
    return meta_by_code, title_index


def reorganize_all_tags(session: Session) -> Dict[str, Any]:
    """
    全量多维标签体系系统性类结构重组、官方元数据映射与清洗自愈：
    1. 确保核心 TagClass 与基础媒体形态存在；
    2. 清理非法 creator 杂质标签（如编号、章节号、纯数字、宣传/特典等）与黑名单标签；
    3. 全量补齐缺失媒体形态的资产单元；
    4. 基于本地元数据缓存精确注入作品创作者、演职员与题材标签（支持标题逆向对齐）；
    5. 依据外部 user_rules.json 执行 creator / va / domain 跨语言同义词合并与称号规整；
    6. 依据 user_rules.domain_hierarchy 构建结构化多级题材分类树；
    7. 安全清理 0 引用的孤立废弃标签；
    8. 确保方案 A 物理落点锚点唯一性并刷新纯内存层级快照缓存。
    """
    logger.info("开始执行全量多维标签体系系统性类结构重组与元数据映射...")
    user_rules = load_user_rules(force_reload=True)

    # 0. 清理任何悬空的关联记录（例如已解散或移除的旧单元）
    session.execute(
        text(
            "DELETE FROM asset_unit_tag_link "
            "WHERE unit_id NOT IN (SELECT id FROM assetunit) "
            "   OR tag_id NOT IN (SELECT id FROM tag)"
        )
    )
    session.flush()

    class_map_objs = ensure_all_classes_and_tags(session, user_rules)
    class_map = {k: v.id for k, v in class_map_objs.items()}

    cr_id = class_map.get("creator")
    contrib_code = user_rules.contributor_class_code
    contrib_id = class_map.get(contrib_code) if contrib_code else None
    dom_id = class_map.get("domain")
    mk_id = class_map["media_kind"]
    wf_id = class_map.get("workflow")

    # 先清理历史污染的非法 creator 标签与黑名单标签
    all_tags_init = session.exec(select(Tag)).all()
    purged_invalid = 0
    for t in all_tags_init:
        if t.tag_class_id == mk_id:
            continue
        t_clean = t.name.strip()
        is_blacklisted = t_clean in user_rules.slang_filter or t_clean in user_rules.ignore_segments
        is_bad_creator = (cr_id is not None and t.tag_class_id == cr_id and not is_valid_creator_candidate(t_clean, user_rules))
        if is_blacklisted or is_bad_creator:
            session.execute(text("UPDATE tag SET parent_id = NULL WHERE parent_id = :tid"), {"tid": t.id})
            session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": t.id})
            session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": t.id})
            session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": t.id})
            purged_invalid += 1
    session.flush()

    all_tags = session.exec(select(Tag)).all()
    tag_by_norm: Dict[str, Tag] = {}
    for t in all_tags:
        tag_by_norm[t.normalized_name] = t
        _, base_norm = normalize_tag_name(t.name)
        tag_by_norm[f"{base_norm}::{t.tag_class_id}"] = t

    existing_links: Set[Tuple[int, int]] = {
        (l.unit_id, l.tag_id)
        for l in session.exec(select(AssetUnitTagLink.unit_id, AssetUnitTagLink.tag_id)).all()
    }
    new_links: List[AssetUnitTagLink] = []

    stats = {
        "total_units": 0,
        "purged_invalid_tags": purged_invalid,
        "media_kind_assigned": 0,
        "coded_collections_processed": 0,
        "creator_links_added": 0,
        "contributor_links_added": 0,
        "domain_links_added": 0,
        "aliases_merged": 0,
        "hierarchy_organized": 0,
        "orphans_cleaned": 0,
    }

    # 1. 通用媒体形态
    t_audio = get_or_create_tag_fast(session, tag_by_norm, "音频", mk_id)
    t_video = get_or_create_tag_fast(session, tag_by_norm, "视频", mk_id)
    t_image = get_or_create_tag_fast(session, tag_by_norm, "图片", mk_id)
    t_bundle = get_or_create_tag_fast(session, tag_by_norm, "复合媒体", mk_id)

    units = session.exec(select(AssetUnit)).all()
    stats["total_units"] = len(units)
    cols_by_id = {c.id: c for c in session.exec(select(Collection)).all()}

    meta_by_code, title_index = _load_catalog_cache_with_title_index()

    def _resolve_col_code(col: Optional[Collection]) -> Optional[str]:
        if not col:
            return None
        code = extract_catalog_id(col.name or "", user_rules) or (
            extract_catalog_id(col.folder_path, user_rules) if col.folder_path else None
        )
        if code:
            return code
        raw_text = f"{col.name or ''} {col.folder_path or ''}"
        for k_prefix, target_code in user_rules.catalog_id_overrides.items():
            if k_prefix in raw_text:
                return target_code
        norm_text = re.sub(r"[\s'\"”’“‘「」『』≪≫《》～~]", "", raw_text)
        for t_norm, cand_code in title_index:
            if t_norm in norm_text:
                return cand_code
        return None

    col_code_map: Dict[int, str] = {}
    for cid, col in cols_by_id.items():
        resolved = _resolve_col_code(col)
        if resolved:
            col_code_map[cid] = resolved

    for cid, col in cols_by_id.items():
        if cid not in col_code_map and col.parent_id and col.parent_id in col_code_map:
            col_code_map[cid] = col_code_map[col.parent_id]

    stmt_u_path = (
        select(AssetUnit.id, AssetFile.file_path)
        .join(AssetFile, AssetUnit.id == AssetFile.asset_unit_id)
        .where(AssetFile.role == "primary")
    )
    unit_path_map: Dict[int, str] = {uid: fp for uid, fp in session.exec(stmt_u_path).all()}

    units_by_code: Dict[str, List[AssetUnit]] = {}
    unit_code_by_uid: Dict[int, str] = {}
    for u in units:
        fp = unit_path_map.get(u.id, "")
        fp_codes = find_all_catalog_ids(fp, user_rules)
        col_code = col_code_map.get(u.collection_id) if u.collection_id else None
        unit_code = fp_codes[-1] if fp_codes else col_code
        if unit_code:
            units_by_code.setdefault(unit_code, []).append(u)
            unit_code_by_uid[u.id] = unit_code

        if u.unit_type == "audio":
            assign_link_fast(session, existing_links, new_links, u.id, t_audio.id, is_primary=True)
            stats["media_kind_assigned"] += 1
        elif u.unit_type == "video":
            assign_link_fast(session, existing_links, new_links, u.id, t_video.id, is_primary=True)
            stats["media_kind_assigned"] += 1
        elif u.unit_type == "image":
            assign_link_fast(session, existing_links, new_links, u.id, t_image.id, is_primary=True)
            stats["media_kind_assigned"] += 1
        elif u.unit_type == "bundle":
            assign_link_fast(session, existing_links, new_links, u.id, t_bundle.id, is_primary=True)
            stats["media_kind_assigned"] += 1

    # 2. 映射外部插件缓存元数据（仅当配置了目录编号且缓存命中时执行）
    t_domain_root: Optional[Tag] = None
    if units_by_code and dom_id and user_rules.domain_root_name:
        t_domain_root = get_or_create_tag_fast(session, tag_by_norm, user_rules.domain_root_name, dom_id)

    reassigned_map: Dict[str, int] = {}
    for t_code, t_list in user_rules.class_reassignments.items():
        tc_id = class_map.get(t_code)
        if tc_id:
            for tn in t_list:
                reassigned_map[tn] = tc_id

    official_domain_pairs: Set[Tuple[int, str]] = set()
    official_unit_creator_name: Dict[int, str] = {}
    for catalog_code, code_units in units_by_code.items():
        meta = meta_by_code.get(catalog_code)
        if not meta:
            meta = fetch_and_cache_catalog_meta(catalog_code, download_cover=False)
            if meta:
                meta_by_code[catalog_code] = meta
        if not meta or not code_units:
            continue

        stats["coded_collections_processed"] += 1

        # A. Creator / publisher -> creator
        creator_val = meta.get("creator") or meta.get("publisher") or meta.get("author")
        if creator_val and str(creator_val).strip() and cr_id:
            clean_creator = apply_creator_cleaning(str(creator_val).strip(), user_rules)
            if is_valid_creator_candidate(clean_creator, user_rules):
                c_tag = get_or_create_tag_fast(session, tag_by_norm, clean_creator, cr_id)
                if c_tag:
                    for u in code_units:
                        official_unit_creator_name[u.id] = clean_creator
                        assign_link_fast(session, existing_links, new_links, u.id, c_tag.id, is_primary=True)
                        stats["creator_links_added"] += 1

        # B. Contributors -> configured contributor facet
        contributors = meta.get("contributors", [])
        if contributors and isinstance(contributors, list) and contrib_id:
            for contrib_name in contributors:
                v_clean = apply_contributor_cleaning(str(contrib_name).strip(), user_rules)
                if v_clean and v_clean.lower() != "n/a" and len(v_clean) <= 30:
                    v_tag = get_or_create_tag_fast(session, tag_by_norm, v_clean, contrib_id)
                    if v_tag:
                        for u in code_units:
                            assign_link_fast(session, existing_links, new_links, u.id, v_tag.id, is_primary=False)
                            stats["contributor_links_added"] += 1

        # C. Tags -> 路由至对应正交元类
        meta_tags = meta.get("tags", [])
        if meta_tags and isinstance(meta_tags, list) and dom_id:
            for d_name in meta_tags:
                d_clean = apply_domain_cleaning(str(d_name).strip(), user_rules)
                if (
                    2 <= len(d_clean) <= 20
                    and not extract_catalog_id(d_clean, user_rules)
                    and d_clean not in user_rules.slang_filter
                    and d_clean not in user_rules.ignore_segments
                ):
                    dest_cid = reassigned_map.get(d_clean, dom_id)
                    dest_pid = (t_domain_root.id if t_domain_root else None) if dest_cid == dom_id else None
                    d_tag = get_or_create_tag_fast(session, tag_by_norm, d_clean, dest_cid, parent_id=dest_pid)
                    if d_tag:
                        for u in code_units:
                            official_domain_pairs.add((u.id, d_clean))
                            assign_link_fast(session, existing_links, new_links, u.id, d_tag.id, is_primary=False)
                            stats["domain_links_added"] += 1

    # 分块提交新增关联
    if new_links:
        chunk_size = 2000
        for i in range(0, len(new_links), chunk_size):
            session.add_all(new_links[i : i + chunk_size])
            session.flush()

    # 3. 跨元类别名合并与称号清洗 (creator, va, domain)
    if cr_id:
        stats["aliases_merged"] += _merge_alias_map_in_class(
            session, user_rules.creator_aliases, cr_id, tag_by_norm, existing_links
        )
        cr_tags = session.exec(select(Tag).where(Tag.tag_class_id == cr_id)).all()
        cr_by_name = {t.name: t for t in cr_tags}
        for t in list(cr_tags):
            if t.id is None:
                continue
            clean_name = apply_creator_cleaning(t.name, user_rules)
            if clean_name != t.name:
                if not is_valid_creator_candidate(clean_name, user_rules):
                    session.execute(text("UPDATE tag SET parent_id = NULL WHERE parent_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": t.id})
                    cr_by_name.pop(t.name, None)
                    stats["purged_invalid_tags"] += 1
                    continue
                target_tag = cr_by_name.get(clean_name)
                if target_tag and target_tag.id != t.id:
                    t_links = session.exec(select(AssetUnitTagLink).where(AssetUnitTagLink.tag_id == t.id)).all()
                    for tl in t_links:
                        if (tl.unit_id, target_tag.id) not in existing_links:
                            session.add(
                                AssetUnitTagLink(
                                    unit_id=tl.unit_id,
                                    tag_id=target_tag.id,
                                    is_primary_landing=tl.is_primary_landing,
                                )
                            )
                            existing_links.add((tl.unit_id, target_tag.id))
                        session.delete(tl)
                        existing_links.discard((tl.unit_id, t.id))
                    session.flush()
                    session.execute(
                        text("UPDATE tag SET parent_id = :cid WHERE parent_id = :tid AND id != :cid"),
                        {"cid": target_tag.id, "tid": t.id},
                    )
                    session.execute(text("UPDATE tag SET parent_id = NULL WHERE parent_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": t.id})
                    session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": t.id})
                    cr_by_name.pop(t.name, None)
                    stats["aliases_merged"] += 1
                else:
                    cr_by_name.pop(t.name, None)
                    t.name = clean_name
                    _, bnorm = normalize_tag_name(clean_name)
                    tag_by_norm[f"{bnorm}::{cr_id}"] = t
                    session.add(t)
                    cr_by_name[clean_name] = t

        # 若缓存元数据已提供标准创作者，自动剥离同单元上残留的其他非标准 creator 标签
        if official_unit_creator_name:
            cr_id_set = {t.id for t in session.exec(select(Tag).where(Tag.tag_class_id == cr_id)).all() if t.id}
            for uid, off_cname in official_unit_creator_name.items():
                off_tag = cr_by_name.get(off_cname)
                if not off_tag or not off_tag.id:
                    continue
                for tid in cr_id_set:
                    if tid != off_tag.id and (uid, tid) in existing_links:
                        session.execute(
                            text("DELETE FROM asset_unit_tag_link WHERE unit_id = :uid AND tag_id = :tid"),
                            {"uid": uid, "tid": tid},
                        )
                        existing_links.discard((uid, tid))

    if contrib_id and user_rules.contributor_aliases:
        stats["aliases_merged"] += _merge_alias_map_in_class(
            session, user_rules.contributor_aliases, contrib_id, tag_by_norm, existing_links
        )

    for facet_code, alias_map in user_rules.facet_aliases.items():
        facet_cid = class_map.get(facet_code)
        if facet_cid and alias_map:
            stats["aliases_merged"] += _merge_alias_map_in_class(
                session, alias_map, facet_cid, tag_by_norm, existing_links
            )

    if dom_id:
        combined_dom_aliases = dict(user_rules.domain_mapping)
        combined_dom_aliases.update(user_rules.domain_aliases)
        stats["aliases_merged"] += _merge_alias_map_in_class(
            session, combined_dom_aliases, dom_id, tag_by_norm, existing_links
        )

    session.flush()

    # 4. 跨元类分面剥离与去重 (将混在 domain 中的 角色人设/互动表现/语种与声学 迁移或合并至独立正交元类)
    if user_rules.class_reassignments:
        all_curr_tags = session.exec(select(Tag)).all()
        tags_by_name_list: Dict[str, List[Tag]] = {}
        for t in all_curr_tags:
            tags_by_name_list.setdefault(t.name, []).append(t)

        for target_code, t_names in user_rules.class_reassignments.items():
            target_cid = class_map.get(target_code)
            if not target_cid:
                continue
            for tname in t_names:
                candidates = tags_by_name_list.get(tname, [])
                if not candidates:
                    continue
                target_tag = next((x for x in candidates if x.tag_class_id == target_cid), None)
                if not target_tag:
                    target_tag = candidates[0]
                    target_tag.tag_class_id = target_cid
                    target_tag.parent_id = None
                    session.add(target_tag)
                    _, bnorm = normalize_tag_name(target_tag.name)
                    tag_by_norm[f"{bnorm}::{target_cid}"] = target_tag
                    stats["hierarchy_organized"] += 1
                # 若其他元类 (如 domain) 存在同名残留副本，合并其关联并删除副本
                for dup in candidates:
                    if dup.id != target_tag.id:
                        dup_links = session.exec(select(AssetUnitTagLink).where(AssetUnitTagLink.tag_id == dup.id)).all()
                        for dl in dup_links:
                            if (dl.unit_id, target_tag.id) not in existing_links:
                                session.add(
                                    AssetUnitTagLink(
                                        unit_id=dl.unit_id,
                                        tag_id=target_tag.id,
                                        is_primary_landing=dl.is_primary_landing,
                                        confidence=dl.confidence,
                                    )
                                )
                                existing_links.add((dl.unit_id, target_tag.id))
                            existing_links.discard((dl.unit_id, dup.id))
                        session.flush()
                        session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": dup.id})
                        session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": dup.id})
                        session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": dup.id})
        session.flush()

    # 4.5 跨元类同义词合并 (例如 domain_aliases 中的别名或其标准主标签已被迁移至 character/interaction/spec)
    if user_rules.domain_aliases:
        all_after_reassign = session.exec(select(Tag)).all()
        by_name_any: Dict[str, Tag] = {t.name: t for t in all_after_reassign}
        for alias_n, canon_n in user_rules.domain_aliases.items():
            if alias_n == canon_n or alias_n not in by_name_any:
                continue
            a_tag = by_name_any[alias_n]
            c_tag = by_name_any.get(canon_n)
            if not c_tag:
                dest_cid = reassigned_map.get(canon_n, dom_id)
                c_tag = get_or_create_tag_fast(session, tag_by_norm, canon_n, dest_cid, parent_id=a_tag.parent_id if dest_cid == a_tag.tag_class_id else None)
                if c_tag:
                    by_name_any[canon_n] = c_tag
            if a_tag.id and c_tag and c_tag.id and a_tag.id != c_tag.id:
                a_links = session.exec(select(AssetUnitTagLink).where(AssetUnitTagLink.tag_id == a_tag.id)).all()
                for al in a_links:
                    if (al.unit_id, c_tag.id) not in existing_links:
                        session.add(
                            AssetUnitTagLink(
                                unit_id=al.unit_id,
                                tag_id=c_tag.id,
                                is_primary_landing=al.is_primary_landing,
                                confidence=al.confidence,
                            )
                        )
                        existing_links.add((al.unit_id, c_tag.id))
                    existing_links.discard((al.unit_id, a_tag.id))
                session.flush()
                session.execute(text("UPDATE tag SET parent_id = :cid WHERE parent_id = :tid AND id != :cid"), {"cid": c_tag.id, "tid": a_tag.id})
                session.execute(text("UPDATE tag SET parent_id = NULL WHERE parent_id = :tid"), {"tid": a_tag.id})
                session.execute(text("DELETE FROM asset_unit_tag_link WHERE tag_id = :tid"), {"tid": a_tag.id})
                session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": a_tag.id})
                session.execute(text("DELETE FROM tag WHERE id = :tid"), {"tid": a_tag.id})
                by_name_any.pop(alias_n, None)
                stats["aliases_merged"] += 1
        session.flush()

    # 5. 依据 user_rules.domain_hierarchy 组织 domain 分类层级树 (支持多根节点如 有声读物 / 精选视频 / 视觉图集)
    if dom_id and user_rules.domain_hierarchy:
        dom_tags = session.exec(select(Tag).where(Tag.tag_class_id == dom_id)).all()
        dom_by_name = {t.name: t for t in dom_tags}
        all_child_names_in_hierarchy = {
            ch for ch_list in user_rules.domain_hierarchy.values() for ch in ch_list
        }
        top_root_names = set(user_rules.domain_roots_by_type.values())
        if user_rules.domain_root_name:
            top_root_names.add(user_rules.domain_root_name)

        root_dom: Optional[Tag] = None
        if user_rules.domain_root_name and not user_rules.domain_roots_by_type:
            root_dom = dom_by_name.get(user_rules.domain_root_name) or get_or_create_tag_fast(
                session, tag_by_norm, user_rules.domain_root_name, dom_id
            )

        for parent_cat_name, child_names in user_rules.domain_hierarchy.items():
            is_top_root = (parent_cat_name in top_root_names) or (
                bool(user_rules.domain_roots_by_type) and parent_cat_name not in all_child_names_in_hierarchy
            )
            default_pid = None if is_top_root else (root_dom.id if root_dom else None)

            parent_tag = dom_by_name.get(parent_cat_name)
            if not parent_tag:
                parent_tag = get_or_create_tag_fast(
                    session, tag_by_norm, parent_cat_name, dom_id, parent_id=default_pid
                )
                if parent_tag:
                    dom_by_name[parent_cat_name] = parent_tag
            elif is_top_root and parent_tag.parent_id is not None:
                parent_tag.parent_id = None
                session.add(parent_tag)
            elif not is_top_root and root_dom and parent_tag.id != root_dom.id and parent_tag.parent_id != root_dom.id:
                parent_tag.parent_id = root_dom.id
                session.add(parent_tag)

            if not parent_tag:
                continue

            for ch_name in child_names:
                ch_tag = dom_by_name.get(ch_name)
                if not ch_tag and ch_name in user_rules.domain_hierarchy:
                    ch_tag = get_or_create_tag_fast(session, tag_by_norm, ch_name, dom_id, parent_id=parent_tag.id)
                    if ch_tag:
                        dom_by_name[ch_name] = ch_tag
                elif ch_tag and ch_tag.id != parent_tag.id and ch_tag.parent_id != parent_tag.id:
                    ch_tag.parent_id = parent_tag.id
                    session.add(ch_tag)
                    stats["hierarchy_organized"] += 1

        # 5.5 物理目录移动后的陈旧路径标签自愈：若单元已移出原分类目录，自动剥离不再匹配的同级路径专属标签（保留官方元数据标签）
        if user_rules.domain_mapping:
            parent_of_dom: Dict[str, str] = {}
            for p_cat, ch_list in user_rules.domain_hierarchy.items():
                for ch_c in ch_list:
                    parent_of_dom[ch_c] = p_cat
            path_exclusive_names = {
                apply_domain_cleaning(k, user_rules) for k in user_rules.domain_mapping
            } - top_root_names
            path_excl_tags = {
                t.id: t.name for t in dom_tags if t.id and t.name in path_exclusive_names
            }
            if path_excl_tags:
                stale_pairs: List[Tuple[int, int]] = []
                for uid, fp in unit_path_map.items():
                    parts = [s.strip() for s in fp.replace("\\", "/").split("/")[:-1] if s.strip()]
                    active_doms = {
                        apply_domain_cleaning(s, user_rules)
                        for s in parts
                        if s in user_rules.domain_mapping
                    }
                    valid_doms = set(active_doms)
                    for d_n in list(active_doms):
                        cur_p = parent_of_dom.get(d_n)
                        while cur_p and cur_p not in valid_doms:
                            valid_doms.add(cur_p)
                            cur_p = parent_of_dom.get(cur_p)
                    for tid, tname in path_excl_tags.items():
                        if (
                            (uid, tid) in existing_links
                            and tname not in valid_doms
                            and (uid, tname) not in official_domain_pairs
                        ):
                            stale_pairs.append((uid, tid))
                for uid, tid in stale_pairs:
                    session.execute(
                        text("DELETE FROM asset_unit_tag_link WHERE unit_id = :uid AND tag_id = :tid"),
                        {"uid": uid, "tid": tid},
                    )
                    existing_links.discard((uid, tid))
                if stale_pairs:
                    session.flush()

    # 6. 依据 user_rules.class_hierarchies 组织其他正交元类 (character, interaction, spec) 的内部层级树
    if user_rules.class_hierarchies:
        for target_code, h_map in user_rules.class_hierarchies.items():
            target_cid = class_map.get(target_code)
            if not target_cid:
                continue
            c_tags = session.exec(select(Tag).where(Tag.tag_class_id == target_cid)).all()
            c_by_name = {t.name: t for t in c_tags}
            for p_name, ch_list in h_map.items():
                p_tag = c_by_name.get(p_name)
                if not p_tag:
                    p_tag = get_or_create_tag_fast(session, tag_by_norm, p_name, target_cid, parent_id=None)
                    if p_tag:
                        c_by_name[p_name] = p_tag
                elif p_tag.parent_id is not None:
                    p_tag.parent_id = None
                    session.add(p_tag)
                if not p_tag:
                    continue
                for ch_name in ch_list:
                    ch_tag = c_by_name.get(ch_name)
                    if ch_tag and ch_tag.id != p_tag.id and ch_tag.parent_id != p_tag.id:
                        ch_tag.parent_id = p_tag.id
                        session.add(ch_tag)
                        stats["hierarchy_organized"] += 1

    session.flush()

    # 6.5 若配置了 domain_roots_by_type 或 domain_root_name，为因位于待分类/散装目录而缺失具体题材标签的单元按主媒体类型补齐根题材兜底
    if dom_id and (user_rules.domain_roots_by_type or user_rules.domain_root_name):
        dom_tag_ids = {t.id for t in session.exec(select(Tag).where(Tag.tag_class_id == dom_id)).all() if t.id}
        units_with_dom = {uid for (uid, tid) in existing_links if tid in dom_tag_ids}
        fallback_dom_links: List[AssetUnitTagLink] = []
        for u in units:
            if u.id not in units_with_dom:
                mtype_key = "video" if u.unit_type in ("video", "bundle") else u.unit_type
                target_root_name = user_rules.domain_roots_by_type.get(mtype_key) or user_rules.domain_root_name
                if target_root_name:
                    r_tag = get_or_create_tag_fast(session, tag_by_norm, target_root_name, dom_id)
                    if r_tag:
                        assign_link_fast(session, existing_links, fallback_dom_links, u.id, r_tag.id, is_primary=True)
        if fallback_dom_links:
            for i in range(0, len(fallback_dom_links), 2000):
                session.add_all(fallback_dom_links[i : i + 2000])
                session.flush()

    # 7. 依据 user_rules.spec_keyword_rules 或集合信息按需补齐 spec 标签
    spec_id = class_map.get("spec")
    if spec_id and (user_rules.spec_keyword_rules or col_code_map):
        spec_parent_by_child: Dict[str, str] = {}
        for p_name, ch_list in user_rules.class_hierarchies.get("spec", {}).items():
            for ch_name in ch_list:
                spec_parent_by_child[ch_name] = p_name

        def _get_spec_tag_on_demand(t_name: str) -> Optional[Tag]:
            p_name = spec_parent_by_child.get(t_name)
            p_tag = get_or_create_tag_fast(session, tag_by_norm, p_name, spec_id) if p_name else None
            return get_or_create_tag_fast(
                session, tag_by_norm, t_name, spec_id, parent_id=p_tag.id if p_tag else None
            )

        stmt_files = select(AssetUnit.id, AssetUnit.title, AssetUnit.collection_id, AssetFile.file_path).join(
            AssetFile, AssetUnit.id == AssetFile.asset_unit_id
        ).where(AssetFile.role == "primary")
        spec_links: List[AssetUnitTagLink] = []
        for uid, utitle, ucid, fpath in session.exec(stmt_files).all():
            full_s = f"{utitle or ''} {fpath or ''}"
            matched_lang = False
            for spec_tag_name, kw_list in user_rules.spec_keyword_rules.items():
                if any(kw.lower() in full_s.lower() for kw in kw_list):
                    st = _get_spec_tag_on_demand(spec_tag_name)
                    if st:
                        assign_link_fast(session, existing_links, spec_links, uid, st.id, is_primary=False)
                        if "语" in spec_tag_name:
                            matched_lang = True
            if not matched_lang and ucid and ucid in col_code_map and user_rules.spec_keyword_rules:
                default_orig_lang = next((k for k in spec_parent_by_child if "原声" in k), "原声")
                st_orig = _get_spec_tag_on_demand(default_orig_lang)
                if st_orig:
                    assign_link_fast(session, existing_links, spec_links, uid, st_orig.id, is_primary=False)

        if spec_links:
            for i in range(0, len(spec_links), 2000):
                session.add_all(spec_links[i : i + 2000])
                session.flush()

    # 7.5 依据外部 user_rules.workflow_mapping 对齐并自愈通用 workflow 状态
    if wf_id and user_rules.workflow_mapping:
        wf_tags = session.exec(select(Tag).where(Tag.tag_class_id == wf_id)).all()
        wf_by_name = {t.name: t for t in wf_tags}
        t_archived = wf_by_name.get("已归档") or get_or_create_tag_fast(session, tag_by_norm, "已归档", wf_id)
        t_pending = wf_by_name.get("待整理") or get_or_create_tag_fast(session, tag_by_norm, "待整理", wf_id)

        wf_links: List[AssetUnitTagLink] = []
        stale_wf_pairs: List[Tuple[int, int]] = []
        for u in units:
            fp = unit_path_map.get(u.id, "")
            parts = [s.strip() for s in fp.replace("\\", "/").split("/")[:-1] if s.strip()]
            matched_wf_names = [user_rules.workflow_mapping[p] for p in parts if p in user_rules.workflow_mapping]
            if matched_wf_names:
                target_wf_name = matched_wf_names[-1]
                target_wf_tag = wf_by_name.get(target_wf_name) or get_or_create_tag_fast(
                    session, tag_by_norm, target_wf_name, wf_id
                )
                if target_wf_tag:
                    wf_by_name[target_wf_name] = target_wf_tag
                    assign_link_fast(session, existing_links, wf_links, u.id, target_wf_tag.id, is_primary=True)
                    if t_archived and target_wf_tag.id != t_archived.id and (u.id, t_archived.id) in existing_links:
                        stale_wf_pairs.append((u.id, t_archived.id))
            else:
                if t_pending and (u.id, t_pending.id) in existing_links:
                    stale_wf_pairs.append((u.id, t_pending.id))
                if t_archived:
                    assign_link_fast(session, existing_links, wf_links, u.id, t_archived.id, is_primary=True)

        for uid, tid in stale_wf_pairs:
            session.execute(
                text("DELETE FROM asset_unit_tag_link WHERE unit_id = :uid AND tag_id = :tid"),
                {"uid": uid, "tid": tid},
            )
            existing_links.discard((uid, tid))

        if wf_links:
            for i in range(0, len(wf_links), 2000):
                session.add_all(wf_links[i : i + 2000])
                session.flush()

        if t_pending and t_archived:
            session.execute(
                text("""
                    DELETE FROM asset_unit_tag_link
                    WHERE tag_id = :arch_id
                      AND unit_id IN (
                          SELECT unit_id FROM asset_unit_tag_link WHERE tag_id = :pend_id
                      )
                """),
                {"arch_id": t_archived.id, "pend_id": t_pending.id},
            )
        session.flush()

    # 8. 清理孤立废弃标签（仅保护通用核心标签与 user_rules 显式声明的层级根节点）
    all_db_tags = session.exec(select(Tag)).all()
    protected_system_names = {
        "音频", "视频", "图片", "复合媒体",
        "待整理", "已归档",
    }
    if user_rules.domain_root_name:
        protected_system_names.add(user_rules.domain_root_name)
    protected_system_names.update(user_rules.domain_roots_by_type.values())
    protected_system_names.update(user_rules.domain_hierarchy.keys())
    for h_map in user_rules.class_hierarchies.values():
        protected_system_names.update(h_map.keys())

    for t in all_db_tags:
        if t.name in protected_system_names:
            continue
        link_cnt = session.exec(
            select(func.count(AssetUnitTagLink.unit_id)).where(AssetUnitTagLink.tag_id == t.id)
        ).one()
        child_cnt = session.exec(select(func.count(Tag.id)).where(Tag.parent_id == t.id)).one()
        if link_cnt == 0 and child_cnt == 0:
            session.execute(text("DELETE FROM tag_alias WHERE tag_id = :tid"), {"tid": t.id})
            session.delete(t)
            stats["orphans_cleaned"] += 1

    # 9. 方案 A 落点唯一性自愈（递归消除祖先链重复 primary_landing 及同元类多重落点）
    for _ in range(3):
        session.execute(text("""
            UPDATE asset_unit_tag_link
            SET is_primary_landing = 0
            WHERE rowid IN (
                SELECT l_parent.rowid
                FROM asset_unit_tag_link l_parent
                JOIN tag t_parent ON l_parent.tag_id = t_parent.id
                WHERE l_parent.is_primary_landing = 1
                  AND EXISTS (
                      SELECT 1 FROM asset_unit_tag_link l_child
                      JOIN tag t_child ON l_child.tag_id = t_child.id
                      WHERE l_child.unit_id = l_parent.unit_id
                        AND l_child.is_primary_landing = 1
                        AND t_child.parent_id = t_parent.id
                  )
            )
        """))

    # 同元类 (TagClass) 落点唯一性兜底：每个 (unit_id, tag_class_id) 最多保留 1 个 is_primary_landing = 1
    session.execute(text("""
        UPDATE asset_unit_tag_link
        SET is_primary_landing = 0
        WHERE rowid IN (
            SELECT rowid FROM (
                SELECT l.rowid,
                       ROW_NUMBER() OVER (
                           PARTITION BY l.unit_id, t.tag_class_id
                           ORDER BY CASE WHEN t.parent_id IS NOT NULL THEN 1 ELSE 0 END DESC,
                                    l.confidence DESC,
                                    l.rowid DESC
                       ) AS rn
                FROM asset_unit_tag_link l
                JOIN tag t ON l.tag_id = t.id
                WHERE l.is_primary_landing = 1
            )
            WHERE rn > 1
        )
    """))

    # 核心元类落点完整性兜底：若某单元在核心元类下已有标签但缺失主落点 (SUM(is_primary_landing) = 0)，
    # 自动将最深层 (叶节点及 parent_id IS NOT NULL 优先)、最高置信度的存活标签提升为主落点
    session.execute(text("""
        UPDATE asset_unit_tag_link
        SET is_primary_landing = 1
        WHERE rowid IN (
            SELECT rowid FROM (
                SELECT ranked.rowid,
                       ROW_NUMBER() OVER (
                           PARTITION BY ranked.unit_id, ranked.tag_class_id
                           ORDER BY ranked.is_leaf DESC,
                                    ranked.has_parent DESC,
                                    ranked.confidence DESC,
                                    ranked.rowid DESC
                       ) AS rn,
                       SUM(ranked.is_primary) OVER (
                           PARTITION BY ranked.unit_id, ranked.tag_class_id
                       ) AS primary_cnt
                FROM (
                    SELECT l.rowid AS rowid,
                           l.unit_id AS unit_id,
                           t.tag_class_id AS tag_class_id,
                           l.confidence AS confidence,
                           CASE WHEN l.is_primary_landing = 1 THEN 1 ELSE 0 END AS is_primary,
                           CASE WHEN t.parent_id IS NOT NULL THEN 1 ELSE 0 END AS has_parent,
                           CASE WHEN EXISTS (
                               SELECT 1
                               FROM asset_unit_tag_link l_ch
                               JOIN tag t_ch ON l_ch.tag_id = t_ch.id
                               WHERE l_ch.unit_id = l.unit_id
                                 AND t_ch.parent_id = t.id
                           ) THEN 0 ELSE 1 END AS is_leaf
                    FROM asset_unit_tag_link l
                    JOIN tag t ON l.tag_id = t.id
                    JOIN tag_class tc ON t.tag_class_id = tc.id
                    WHERE tc.code IN ('media_kind', 'domain', 'creator', 'workflow')
                ) AS ranked
            )
            WHERE primary_cnt = 0 AND rn = 1
        )
    """))

    session.commit()
    TagHierarchyCacheManager.invalidate()
    logger.info("全量标签系统性重组与元数据映射完成！指标: %s", stats)
    return stats


cleanup_and_reorganize_media_kind_tags = reorganize_all_tags

if __name__ == "__main__":
    from app.core.db import engine
    with Session(engine) as s:
        res = reorganize_all_tags(s)
        print("Reorganize All Tags Result:", res)
