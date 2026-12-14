"""
MuseFlow (灵眸流) — 用户专属规则加载器 (User Rules Configuration Loader)

架构设计：
1. 彻底解耦：核心框架不包含任何特定领域正则、特定创作者别名、称号后缀或垂直工作流词表。
2. 规则外挂：自动加载用户本地专属的 `user_rules.json`（位于 DATA_DIR/config/ 或环境变量 MUSEFLOW_USER_RULES）。
3. 优雅降级：若用户未提供配置文件，默认回退为空规则集，通用引擎按标准模式运行。
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from app.core.config import DATA_DIR

logger = logging.getLogger("museflow.user_rules")


class UserRules(BaseModel):
    """用户本地自定义规则配置模型 (完全领域无关的通用 Schema)"""

    creator_aliases: Dict[str, str] = Field(
        default_factory=dict,
        description="创作者别名规范化映射",
    )
    contributor_aliases: Dict[str, str] = Field(
        default_factory=dict,
        description="协作者/演职员多语言或括弧别名规范化映射",
    )
    facet_aliases: Dict[str, Dict[str, str]] = Field(
        default_factory=dict,
        description="按自定义元类标识配置的别名归一化映射 {class_code: {alias: canonical}}",
    )
    domain_aliases: Dict[str, str] = Field(
        default_factory=dict,
        description="题材/流派跨语言近义词归一化映射",
    )
    domain_hierarchy: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="题材/流派父子层级树定义 {父标签名: [子标签名列表]}",
    )
    class_reassignments: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="跨元类标签重分配映射 {target_class_code: [tag_names]}",
    )
    class_hierarchies: Dict[str, Dict[str, List[str]]] = Field(
        default_factory=dict,
        description="各元类内部父子层级树定义 {class_code: {parent_name: [child_names]}}",
    )
    domain_root_name: Optional[str] = Field(
        default=None,
        description="domain 分类树的默认根标签名称（可选，如由 user_rules.json 指定）",
    )
    domain_roots_by_type: Dict[str, str] = Field(
        default_factory=dict,
        description="按主媒体类型 (audio/video/image) 分别指定的默认根题材标签名称",
    )
    spec_keyword_rules: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="规格标签关键词自动推断规则 {标签名: [路径或标题关键词列表]}",
    )
    catalog_id_patterns: List[str] = Field(
        default_factory=list,
        description="可选的外部目录编号匹配正则列表（默认为空，不启用任何硬编码编号规则）",
    )
    catalog_id_overrides: Dict[str, str] = Field(
        default_factory=dict,
        description="特定目录名片段到外部目录编号的显式映射",
    )
    contributor_class_code: Optional[str] = Field(
        default=None,
        description="可选的协作者/演职员元类标识（如 cast / guest / contributor）",
    )
    creator_parent_dirs: List[str] = Field(
        default_factory=list,
        description="子目录直接代表创作者名称的父目录集合",
    )
    known_creator_dirs: Dict[str, str] = Field(
        default_factory=dict,
        description="特定目录名直接映射为创作者标签",
    )
    strip_suffixes: List[str] = Field(
        default_factory=list,
        description="需要从创作者名字末尾剔除的特定称号/后缀",
    )
    slang_filter: List[str] = Field(
        default_factory=list,
        description="非语义/脏标签/黑名单过滤",
    )
    domain_mapping: Dict[str, str] = Field(
        default_factory=dict,
        description="物理目录名到题材流派标签的映射",
    )
    workflow_mapping: Dict[str, str] = Field(
        default_factory=dict,
        description="物理目录名到工作流状态标签的映射",
    )
    workflow_isolation_subfolder: str = Field(
        default="待整理",
        description="条件分流子目录默认名称",
    )
    workflow_isolation_keywords: List[str] = Field(
        default_factory=list,
        description="条件分流匹配的目录/标题关键词列表",
    )
    workflow_isolation_extensions: List[str] = Field(
        default_factory=list,
        description="条件分流匹配的伴随文件扩展名列表（如 .srt, .vtt, .lrc）",
    )
    ignore_segments: List[str] = Field(
        default_factory=list,
        description="自定义在解析物理路径时需要忽略的文件夹名称",
    )
    ignored_dir_names: List[str] = Field(
        default_factory=list,
        description="扫描物理目录树时直接跳过的缓存或非媒体垃圾子目录名称",
    )
    container_bucket_dirs: List[str] = Field(
        default_factory=list,
        description="作为分类或批次容器大桶（而非单一作品）处理的目录名集合",
    )
    atomic_bundle_containers: List[str] = Field(
        default_factory=list,
        description="其下叶级目录应作为单一不可拆分复合包单元 (AssetUnit) 纳管的容器目录名集合",
    )
    accessory_dir_patterns: List[str] = Field(
        default_factory=list,
        description="自定义作品内部附属/花絮/变体子目录名称的正则匹配列表",
    )
    non_creator_patterns: List[str] = Field(
        default_factory=list,
        description="自定义排除在创作者方括号提取之外的正则匹配列表",
    )


_CACHED_USER_RULES: Optional[UserRules] = None


def get_user_rules_file_path() -> Optional[Path]:
    """探测用户自定义规则文件的物理落点"""
    env_path = os.getenv("MUSEFLOW_USER_RULES")
    if env_path:
        p = Path(env_path).resolve()
        if p.exists() and p.is_file():
            return p
        return None

    standard_path = DATA_DIR / "config" / "user_rules.json"
    if standard_path.exists() and standard_path.is_file():
        return standard_path

    cwd_path = Path("user_rules.json").resolve()
    if cwd_path.exists() and cwd_path.is_file():
        return cwd_path

    return None


def load_user_rules(force_reload: bool = False) -> UserRules:
    """加载用户专属规则配置（单例缓存 + 安全回退）"""
    global _CACHED_USER_RULES
    if _CACHED_USER_RULES is not None and not force_reload:
        return _CACHED_USER_RULES

    rule_file = get_user_rules_file_path()
    if not rule_file:
        _CACHED_USER_RULES = UserRules()
        return _CACHED_USER_RULES

    try:
        with open(rule_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            rules = UserRules(**data)
            logger.info(
                "Loaded custom user rules from %s (%d creator aliases, %d domain aliases)",
                rule_file,
                len(rules.creator_aliases),
                len(rules.domain_aliases),
            )
            _CACHED_USER_RULES = rules
            return rules
    except Exception as e:
        logger.warning("Failed to parse user rules from %s: %s. Fallback to empty rules.", rule_file, e)
        _CACHED_USER_RULES = UserRules()
        return _CACHED_USER_RULES


def extract_catalog_id(text: str, rules: Optional[UserRules] = None) -> Optional[str]:
    """
    Extract an optional external catalog identifier using user-configured regex patterns.
    Returns None when no `catalog_id_patterns` are configured in `user_rules.json`.
    """
    if not text:
        return None
    active_rules = rules if rules is not None else load_user_rules()
    for pat in active_rules.catalog_id_patterns:
        try:
            m = re.search(pat, text, re.IGNORECASE)
        except re.error:
            continue
        if m:
            matched = m.group(1) if m.lastindex else m.group(0)
            if matched:
                return matched.upper()
    return None


def find_all_catalog_ids(text: str, rules: Optional[UserRules] = None) -> List[str]:
    """Find all matching external catalog identifiers using user-configured regex patterns."""
    if not text:
        return []
    active_rules = rules if rules is not None else load_user_rules()
    found: List[str] = []
    for pat in active_rules.catalog_id_patterns:
        try:
            for m in re.finditer(pat, text, re.IGNORECASE):
                matched = m.group(1) if m.lastindex else m.group(0)
                if matched:
                    found.append(matched.upper())
        except re.error:
            continue
    return found


def apply_creator_cleaning(raw_name: str, rules: Optional[UserRules] = None) -> str:
    """基于用户外挂规则清洗创作者名称"""
    if not raw_name:
        return ""
    if rules is None:
        rules = load_user_rules()

    name = raw_name.strip()

    if name in rules.creator_aliases:
        return rules.creator_aliases[name]

    for sfx in rules.strip_suffixes:
        if name.endswith(sfx) and len(name) > len(sfx) + 1:
            clean = name[: -len(sfx)].strip()
            return rules.creator_aliases.get(clean, clean)

    return name


def apply_contributor_cleaning(raw_name: str, rules: Optional[UserRules] = None) -> str:
    """基于用户外挂规则清洗并归一化协作者/演职员名称"""
    if not raw_name:
        return ""
    if rules is None:
        rules = load_user_rules()

    name = raw_name.strip()
    if name in rules.contributor_aliases:
        return rules.contributor_aliases[name]
    return name


def apply_domain_cleaning(raw_name: str, rules: Optional[UserRules] = None) -> str:
    """基于用户外挂规则清洗并归一化题材/流派名称"""
    if not raw_name:
        return ""
    if rules is None:
        rules = load_user_rules()

    name = raw_name.strip()
    if name in rules.domain_mapping:
        name = rules.domain_mapping[name]
    if name in rules.domain_aliases:
        name = rules.domain_aliases[name]
    return name
