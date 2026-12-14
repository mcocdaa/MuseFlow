import logging
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from sqlmodel import Session, select

from app.core.config import (
    SUPPORTED_AUDIO_EXTS,
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_VIDEO_EXTS,
)
from app.core.path_resolver import resolve_physical_path, is_nas_online, is_network_or_nas_path
from app.core.user_rules import extract_catalog_id, load_user_rules
from app.models.entities import (
    AssetFile,
    AssetUnit,
    Collection,
    MaintenanceLeaseLock,
    ProjectionJournal,
)
from app.services.catalog_importer import fetch_and_cache_catalog_meta

logger = logging.getLogger("museflow.physical_organizer")


def get_active_maintenance_locks() -> List[Dict[str, Any]]:
    """返回所有当前处于物理整理维护中的文件夹及租约信息 (落库防死锁)"""
    from app.core.db import engine
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            locks = session.exec(
                select(MaintenanceLeaseLock).where(MaintenanceLeaseLock.expires_at > now)
            ).all()
            return [
                {
                    "folder_path": l.folder_path,
                    "reason": l.reason,
                    "owner_token": l.owner_token,
                    "locked_at": l.locked_at.isoformat(),
                    "expires_at": l.expires_at.isoformat(),
                }
                for l in locks
            ]
    except Exception as e:
        logger.warning(f"Failed to query maintenance locks: {e}")
        return []


def acquire_maintenance_lock(
    folder_path: str, reason: str, owner_token: str = "triage", lease_seconds: int = 600
) -> bool:
    """获取某个物理目录的持久化租约锁 (默认 10 分钟自动超时，防崩溃僵尸锁)"""
    from app.core.db import engine
    p_str = str(resolve_physical_path(folder_path))
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            # 清理历史已过期的死锁
            expired = session.exec(
                select(MaintenanceLeaseLock).where(MaintenanceLeaseLock.expires_at < now)
            ).all()
            for exp in expired:
                session.delete(exp)

            existing = session.get(MaintenanceLeaseLock, p_str)
            if existing and existing.expires_at > now and existing.owner_token != owner_token:
                return False

            lock = MaintenanceLeaseLock(
                folder_path=p_str,
                reason=reason,
                owner_token=owner_token,
                locked_at=now,
                expires_at=now + timedelta(seconds=lease_seconds),
            )
            session.merge(lock)
            session.commit()
            return True
    except Exception as e:
        logger.error(f"Failed to acquire lease lock for {p_str}: {e}")
        return False


def release_maintenance_lock(folder_path: str, owner_token: Optional[str] = None) -> None:
    """释放某个物理目录的维护租约锁"""
    from app.core.db import engine
    p_str = str(resolve_physical_path(folder_path))
    try:
        with Session(engine) as session:
            lock = session.get(MaintenanceLeaseLock, p_str)
            if lock:
                if owner_token is None or lock.owner_token == owner_token:
                    session.delete(lock)
                    session.commit()
    except Exception as e:
        logger.warning(f"Failed to release maintenance lock for {p_str}: {e}")


def is_folder_in_maintenance(folder_path: str) -> Optional[Dict[str, Any]]:
    """检查某个路径（或其父目录）是否正处于维护整理中"""
    p_str = str(resolve_physical_path(folder_path))
    active_locks = get_active_maintenance_locks()
    for info in active_locks:
        locked_path = info["folder_path"]
        if (
            p_str == locked_path
            or p_str.startswith(locked_path.rstrip("/\\") + "/")
            or p_str.startswith(locked_path.rstrip("/\\") + "\\")
        ):
            return info
    return None


class PhysicalActionItem:
    def __init__(
        self,
        action_type: str, # "rename_dir", "move_dir", "set_mtime", "move_file", "create_dir"
        src_path: str,
        dst_path: Optional[str] = None,
        mtime_timestamp: Optional[float] = None,
        mtime_iso: Optional[str] = None,
        description: str = "",
        collection_id: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.action_type = action_type
        self.src_path = src_path
        self.dst_path = dst_path
        self.mtime_timestamp = mtime_timestamp
        self.mtime_iso = mtime_iso
        self.description = description
        self.collection_id = collection_id
        self.metadata = metadata or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_type": self.action_type,
            "src_path": self.src_path,
            "dst_path": self.dst_path,
            "mtime_timestamp": self.mtime_timestamp,
            "mtime_iso": self.mtime_iso,
            "description": self.description,
            "collection_id": self.collection_id,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PhysicalActionItem":
        return cls(
            action_type=data["action_type"],
            src_path=data["src_path"],
            dst_path=data.get("dst_path"),
            mtime_timestamp=data.get("mtime_timestamp"),
            mtime_iso=data.get("mtime_iso"),
            description=data.get("description", ""),
            collection_id=data.get("collection_id"),
            metadata=data.get("metadata", {}),
        )


class PhysicalTriagePlan:
    def __init__(
        self,
        target_folder: str,
        rule_name: str,
        summary: str,
        actions: List[PhysicalActionItem],
        plan_id: Optional[str] = None,
    ):
        self.plan_id = plan_id or str(uuid.uuid4())
        self.target_folder = target_folder
        self.rule_name = rule_name
        self.summary = summary
        self.actions = actions
        self.created_at = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "target_folder": self.target_folder,
            "rule_name": self.rule_name,
            "summary": self.summary,
            "created_at": self.created_at,
            "total_actions": len(self.actions),
            "actions": [a.to_dict() for a in self.actions],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PhysicalTriagePlan":
        actions = [PhysicalActionItem.from_dict(a) for a in data.get("actions", [])]
        plan = cls(
            target_folder=data["target_folder"],
            rule_name=data.get("rule_name", "custom"),
            summary=data.get("summary", ""),
            actions=actions,
            plan_id=data.get("plan_id"),
        )
        plan.created_at = data.get("created_at", datetime.now(timezone.utc).isoformat())
        return plan


def _folder_matches_criteria(
    entry: Path,
    title: str,
    keywords: List[str],
    extensions: List[str],
) -> bool:
    """Generic rule-driven matcher checking folder name/title keywords and companion file extensions."""
    norm_keywords = [k.strip().lower() for k in keywords if k and k.strip()]
    norm_exts = {
        (e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}")
        for e in extensions
        if e and e.strip()
    }
    if not norm_keywords and not norm_exts:
        return False

    name_check = f"{entry.name} {title}".lower()
    if norm_keywords and any(k in name_check for k in norm_keywords):
        return True

    try:
        for p in entry.iterdir():
            p_name_lower = p.name.lower()
            if norm_keywords and any(k in p_name_lower for k in norm_keywords):
                return True
            if norm_exts and p.is_file() and p.suffix.lower() in norm_exts:
                return True
            if p.is_dir():
                try:
                    for sub in p.iterdir():
                        if norm_keywords and any(k in sub.name.lower() for k in norm_keywords):
                            return True
                        if norm_exts and sub.is_file() and sub.suffix.lower() in norm_exts:
                            return True
                except OSError:
                    pass
    except OSError:
        pass
    return False


def inspect_directory_assets(session: Session, target_folder_str: str) -> Dict[str, Any]:
    """
    深度探查指定作用域文件夹内的资产情况：
    - 统计总大小、文件数、子文件夹数
    - 识别命中用户配置目录编号模式的条目及其发布日期、元信息
    - 识别散落图片/音视频
    - 关联已入库的 Collection 和 AssetUnit
    """
    target_path = resolve_physical_path(target_folder_str)
    if not target_path.exists() or not target_path.is_dir():
        return {"error": f"Target folder does not exist or is not a directory: {target_folder_str}"}

    user_rules = load_user_rules()
    coded_candidates: List[Tuple[Path, str]] = []
    loose_images: List[str] = []
    loose_audios: List[str] = []
    loose_videos: List[str] = []
    subdirectories: List[str] = []

    for entry in sorted(target_path.iterdir()):
        if entry.is_dir():
            subdirectories.append(entry.name)
            cid = extract_catalog_id(entry.name, user_rules)
            if cid:
                coded_candidates.append((entry, cid))
        elif entry.is_file():
            ext = entry.suffix.lower()
            if ext in SUPPORTED_IMAGE_EXTS:
                loose_images.append(entry.name)
            elif ext in SUPPORTED_AUDIO_EXTS:
                loose_audios.append(entry.name)
            elif ext in SUPPORTED_VIDEO_EXTS:
                loose_videos.append(entry.name)

    def _fetch_meta(item: Tuple[Path, str]):
        entry, cid = item
        meta = fetch_and_cache_catalog_meta(cid, download_cover=False)
        return entry, cid, meta

    coded_results = []
    if coded_candidates:
        with ThreadPoolExecutor(max_workers=min(8, len(coded_candidates))) as executor:
            coded_results = list(executor.map(_fetch_meta, coded_candidates))

    coded_works: List[Dict[str, Any]] = []
    for entry, cid, meta in coded_results:
        col = session.exec(select(Collection).where(Collection.folder_path == str(entry))).first()
        title = meta.get("title") if meta else entry.name
        matches_isolation_rule = _folder_matches_criteria(
            entry,
            title,
            user_rules.workflow_isolation_keywords,
            user_rules.workflow_isolation_extensions,
        )
        release_date = meta.get("release") or meta.get("regist_date") if meta else None

        stat = entry.stat()
        current_mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()

        coded_works.append({
            "folder_name": entry.name,
            "folder_path": str(entry),
            "code": cid,
            "title": title,
            "creator": (meta.get("creator") or meta.get("publisher") or "") if meta else "",
            "contributors": meta.get("contributors", []) if meta else [],
            "matches_criteria": matches_isolation_rule,
            "release_date": release_date,
            "current_mtime": current_mtime,
            "collection_id": col.id if col else None,
        })

    return {
        "status": "success",
        "target_folder": str(target_path),
        "total_subdirectories": len(subdirectories),
        "total_works": len(coded_works),
        "works": coded_works,
        "loose_images": loose_images,
        "loose_audios": loose_audios,
        "loose_videos": loose_videos,
    }


def plan_metadata_normalization_and_dates(
    session: Session,
    target_folder_str: str,
    rename_template: str = "[{code}] {title}",
    update_mtime_to_release: bool = True,
) -> PhysicalTriagePlan:
    """
    方案生成器 1：作品文件夹标准化与发布日期对齐
    - 规范化重命名为例如：[AB123456] 标准作品标题
    - 修改文件夹 mtime 为作品官方发布的时间
    - 绑定数据库 Collection 和 AssetFile 路径自愈
    """
    inspection = inspect_directory_assets(session, target_folder_str)
    if "error" in inspection:
        raise ValueError(inspection["error"])

    target_path = resolve_physical_path(target_folder_str)
    actions: List[PhysicalActionItem] = []

    for work in inspection.get("works", []):
        old_folder = Path(work["folder_path"])
        item_code = work["code"]
        title = work["title"] or old_folder.name
        # 清理非法字符用于文件夹命名
        clean_title = re.sub(r'[\\/*?:"<>|]', "", title).strip()
        # 去除 title 中前缀的编号，避免格式化后出现重复编号前缀
        clean_title = re.sub(r'^\[?' + re.escape(item_code) + r'\]?\s*[-_]?\s*', '', clean_title, flags=re.I).strip()
        if len(clean_title) > 160:
            clean_title = clean_title[:160].strip()
        if not clean_title:
            clean_title = item_code
        new_folder_name = rename_template.format(code=item_code, title=clean_title)
        new_folder = target_path / new_folder_name

        col_id = work.get("collection_id")

        # 1. 重命名动作 (若名字不同)
        if old_folder.name != new_folder_name and not new_folder.exists():
            actions.append(
                PhysicalActionItem(
                    action_type="rename_dir",
                    src_path=str(old_folder),
                    dst_path=str(new_folder),
                    description=f"标准化重命名：{old_folder.name} -> {new_folder_name}",
                    collection_id=col_id,
                    metadata={"code": item_code, "new_title": clean_title},
                )
            )
            folder_for_time = new_folder
        else:
            folder_for_time = old_folder

        # 2. 对齐发布时间动作
        rel_date_str = work.get("release_date")
        if update_mtime_to_release and rel_date_str:
            try:
                # 支持 2022-05-18 或 2022-05-18 00:00:00
                if " " in rel_date_str:
                    dt = datetime.strptime(rel_date_str.split(".")[0], "%Y-%m-%d %H:%M:%S")
                else:
                    dt = datetime.strptime(rel_date_str[:10], "%Y-%m-%d")
                dt = dt.replace(tzinfo=timezone.utc)
                ts = dt.timestamp()

                actions.append(
                    PhysicalActionItem(
                        action_type="set_mtime",
                        src_path=str(folder_for_time),
                        dst_path=str(folder_for_time),
                        mtime_timestamp=ts,
                        mtime_iso=dt.isoformat(),
                        description=f"修改文件夹时间为官方发布日期：{dt.strftime('%Y-%m-%d')}",
                        collection_id=col_id,
                        metadata={"release_date": rel_date_str},
                    )
                )
            except Exception as e:
                logger.warning(f"Failed to parse release date {rel_date_str}: {e}")

    summary = (
        f"在作用域「{target_path.name}」内对 {len(inspection.get('works', []))} 个作品执行物理整理："
        f"共计规划 {len([a for a in actions if a.action_type == 'rename_dir'])} 项目录规范重命名，"
        f"以及 {len([a for a in actions if a.action_type == 'set_mtime'])} 项发布时间对齐。"
    )

    return PhysicalTriagePlan(
        target_folder=str(target_path),
        rule_name="metadata_normalization_and_dates",
        summary=summary,
        actions=actions,
    )


def plan_workflow_subfolder_isolation(
    session: Session,
    target_folder_str: str,
    subfolder_name: Optional[str] = None,
    match_keywords: Optional[List[str]] = None,
    match_extensions: Optional[List[str]] = None,
    invert_match: bool = True,
) -> PhysicalTriagePlan:
    """
    方案生成器 2：基于用户规则的条件子目录分流归档 (Rule-Driven Workflow Subfolder Isolation)
    - 按用户配置的关键词 / 伴随文件扩展名筛选目标目录下的子文件夹
    - 当 invert_match=True 时，将未命中条件的目录移入 {target_folder}/{subfolder_name}/
    - 当 invert_match=False 时，将命中条件的目录移入 {target_folder}/{subfolder_name}/
    """
    target_path = resolve_physical_path(target_folder_str)
    if not target_path.exists() or not target_path.is_dir():
        raise ValueError(f"Target folder does not exist or is not a directory: {target_folder_str}")

    user_rules = load_user_rules()
    resolved_subfolder = (subfolder_name or user_rules.workflow_isolation_subfolder or "待整理").strip()
    keywords = match_keywords if match_keywords is not None else user_rules.workflow_isolation_keywords
    extensions = match_extensions if match_extensions is not None else user_rules.workflow_isolation_extensions
    dest_dir = target_path / resolved_subfolder

    actions: List[PhysicalActionItem] = []

    if not keywords and not extensions:
        summary = (
            f"作用域「{target_path.name}」未配置分流筛选条件（请在选项或 user_rules.json 中指定关键词或扩展名），"
            "规划 0 项操作。"
        )
        return PhysicalTriagePlan(
            target_folder=str(target_path),
            rule_name="workflow_subfolder_isolation",
            summary=summary,
            actions=[],
        )

    matched_folders: List[Path] = []
    for entry in sorted(target_path.iterdir()):
        if not entry.is_dir() or entry == dest_dir:
            continue
        matched = _folder_matches_criteria(entry, entry.name, keywords, extensions)
        should_isolate = (not matched) if invert_match else matched
        if should_isolate:
            matched_folders.append(entry)

    if matched_folders and not dest_dir.exists():
        actions.append(
            PhysicalActionItem(
                action_type="create_dir",
                src_path=str(dest_dir),
                dst_path=str(dest_dir),
                description=f"创建分流归档子目录：{resolved_subfolder}",
            )
        )

    for old_folder in matched_folders:
        col = session.exec(select(Collection).where(Collection.folder_path == str(old_folder))).first()
        new_folder = dest_dir / old_folder.name
        actions.append(
            PhysicalActionItem(
                action_type="move_dir",
                src_path=str(old_folder),
                dst_path=str(new_folder),
                description=f"按工作流规则移入子目录：{old_folder.name} -> {resolved_subfolder}/",
                collection_id=col.id if col else None,
                metadata={"title": old_folder.name},
            )
        )

    summary = (
        f"在作用域「{target_path.name}」内执行条件分流：发现 {len(actions)} 项操作，"
        f"拟将匹配项归入「{resolved_subfolder}/」子目录。"
    )

    return PhysicalTriagePlan(
        target_folder=str(target_path),
        rule_name="workflow_subfolder_isolation",
        summary=summary,
        actions=actions,
    )


def plan_interactive_topology(
    session: Session,
    target_folder_str: str,
    topology_mapping: Dict[str, List[str]], # {"壁纸/原神": ["*.png", "genshin_*"], ...}
    summary: str = "自定义智能拓扑结构归类",
) -> PhysicalTriagePlan:
    """
    方案生成器 3：与 Agent 讨论定制的任意目录拓扑
    - 接收用户与 Agent 商讨确定的文件夹结构映射
    - 将目标目录下的散落文件移动至规划子目录
    """
    target_path = resolve_physical_path(target_folder_str)
    if not target_path.exists() or not target_path.is_dir():
        raise ValueError(f"Target folder does not exist: {target_folder_str}")

    actions: List[PhysicalActionItem] = []

    for sub_rel_path, patterns in topology_mapping.items():
        sub_dir = target_path / sub_rel_path
        if not sub_dir.exists():
            actions.append(
                PhysicalActionItem(
                    action_type="create_dir",
                    src_path=str(sub_dir),
                    dst_path=str(sub_dir),
                    description=f"创建目标拓扑目录：{sub_rel_path}",
                )
            )

        matched_files = set()
        for p in patterns:
            for f in target_path.glob(p):
                if f.is_file() and f.parent == target_path: # 只针对当前散落顶层的文件
                    matched_files.add(f)

        for mf in sorted(matched_files):
            dst_file = sub_dir / mf.name
            actions.append(
                PhysicalActionItem(
                    action_type="move_file",
                    src_path=str(mf),
                    dst_path=str(dst_file),
                    description=f"归档散落文件：{mf.name} -> {sub_rel_path}/",
                )
            )

    return PhysicalTriagePlan(
        target_folder=str(target_path),
        rule_name="custom_topology",
        summary=summary,
        actions=actions,
    )


def execute_triage_plan(
    session: Session,
    plan: PhysicalTriagePlan,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    执行物理重组方案：
    1. 激活受控维护锁，提示前端用户该目录作品正处在维护整理中；
    2. 执行物理磁盘操作 (目录创建、改名、搬移、utime 修改)；
    3. 同步原子自愈 SQLite 数据库索引 (Collection.folder_path, AssetFile.file_path)；
    4. 释放维护锁，返回执行报告。
    """
    target_folder = plan.target_folder
    
    if dry_run:
        return {
            "status": "dry_run",
            "message": "干跑预演完成，未修改任何物理文件与数据库",
            "plan": plan.to_dict(),
        }

    # 检查网络/NAS 存活状态
    if is_network_or_nas_path(target_folder) and not is_nas_online():
        raise RuntimeError("NAS 存储网络当前离线，拒绝执行物理搬迁，防止数据损坏")

    # 1. 挂上持久化租约锁 (默认 10 分钟自动超时防死锁)
    if not acquire_maintenance_lock(target_folder, plan.summary, owner_token=plan.plan_id):
        raise RuntimeError(f"目标目录已处于维护锁定期，拒绝重入操作: {target_folder}")

    executed_count = 0
    errors: List[str] = []

    try:
        # 步骤 1：批量记录 PENDING 意图日志 (两阶段日志预写)
        journals: List[Tuple[ProjectionJournal, PhysicalActionItem]] = []
        for action in plan.actions:
            j = ProjectionJournal(
                plan_id=plan.plan_id,
                action_type=action.action_type,
                src_path=action.src_path,
                dst_path=action.dst_path,
                status="PENDING",
            )
            session.add(j)
            journals.append((j, action))
        session.commit()

        # 步骤 2：在 DB 事务外部执行物理磁盘操作 (绝不在长事务内持有 SQLite 锁)
        path_mapping_updates: List[Tuple[str, str, str, Optional[str]]] = []  # (type, src, dst, new_title)

        for journal_entry, action in journals:
            try:
                if action.action_type == "create_dir":
                    p = Path(action.src_path)
                    p.mkdir(parents=True, exist_ok=True)
                    journal_entry.status = "EXECUTED"
                    executed_count += 1

                elif action.action_type in ("rename_dir", "move_dir"):
                    src = Path(action.src_path)
                    dst = Path(action.dst_path) if action.dst_path else None
                    if not src.exists() or not dst:
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)

                    # 物理位移 (安全处理跨卷与同卷)
                    src_str = str(src.resolve())

                    shutil.move(str(src), str(dst))

                    path_mapping_updates.append(
                        ("dir", src_str, str(dst.resolve()), action.metadata.get("new_title"))
                    )
                    journal_entry.status = "EXECUTED"
                    executed_count += 1

                elif action.action_type == "move_file":
                    src = Path(action.src_path)
                    dst = Path(action.dst_path) if action.dst_path else None
                    if not src.exists() or not dst:
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)

                    src_str = str(src.resolve())

                    shutil.move(str(src), str(dst))

                    path_mapping_updates.append(
                        ("file", src_str, str(dst.resolve()), None)
                    )
                    journal_entry.status = "EXECUTED"
                    executed_count += 1

                elif action.action_type == "set_mtime":
                    target = Path(action.src_path)
                    ts = action.mtime_timestamp
                    if target.exists() and ts:
                        try:
                            os.utime(str(target), (ts, ts))
                            journal_entry.status = "EXECUTED"
                            executed_count += 1
                        except PermissionError:
                            logger.warning(
                                f"PermissionError: cannot update mtime on {target}. "
                                "DrvFs mount requires '-o uid=1000' for non-root utime."
                            )

            except Exception as e:
                err_msg = f"Failed action {action.action_type} for {action.src_path}: {e}"
                logger.error(err_msg)
                errors.append(err_msg)
                journal_entry.status = "FAILED"
                journal_entry.error_message = str(e)
                # 物理出错时中止后续搬迁
                break

        # 步骤 3：单次短事务批量原子自愈数据库 (毫秒级短事务，绝不产生锁死)
        try:
            for item_type, src_s, dst_s, new_title in path_mapping_updates:
                if item_type == "dir":
                    src_prefix = src_s.rstrip("/\\") + "/"
                    cols = session.exec(select(Collection).where(Collection.folder_path.startswith(src_s))).all()
                    for c in cols:
                        if c.folder_path == src_s:
                            c.folder_path = dst_s
                            if new_title:
                                c.name = new_title
                            session.add(c)
                        elif c.folder_path and c.folder_path.startswith(src_prefix):
                            c.folder_path = c.folder_path.replace(src_s, dst_s, 1)
                            session.add(c)

                    affected_unit_ids = set()
                    files = session.exec(select(AssetFile).where(AssetFile.file_path.startswith(src_s))).all()
                    for f in files:
                        if f.file_path == src_s or f.file_path.startswith(src_prefix):
                            f.file_path = f.file_path.replace(src_s, dst_s, 1)
                            session.add(f)
                            if f.asset_unit_id:
                                affected_unit_ids.add(f.asset_unit_id)

                    if affected_unit_ids:
                        a_units = session.exec(select(AssetUnit).where(AssetUnit.id.in_(affected_unit_ids))).all()
                        for au in a_units:
                            dyn = dict(au.dynamic_attributes or {})
                            fp_dyn = dyn.get("folder_path")
                            if fp_dyn and (fp_dyn == src_s or fp_dyn.startswith(src_prefix)):
                                if fp_dyn == src_s and new_title:
                                    au.title = new_title
                                dyn["folder_path"] = fp_dyn.replace(src_s, dst_s, 1)
                                au.dynamic_attributes = dyn
                                session.add(au)

                elif item_type == "file":
                    f_rec = session.exec(select(AssetFile).where(AssetFile.file_path == src_s)).first()
                    if f_rec:
                        f_rec.file_path = dst_s
                        f_rec.file_name = Path(dst_s).name
                        session.add(f_rec)

            for j, _ in journals:
                if j.status == "EXECUTED":
                    j.status = "COMMITTED"
                session.add(j)

            session.commit()
        except Exception as db_err:
            session.rollback()
            err_msg = f"Database batch path reconciliation failed: {db_err}"
            logger.critical(err_msg)
            errors.append(err_msg)

    finally:
        # 释放持久化租约锁
        release_maintenance_lock(target_folder, owner_token=plan.plan_id)

    return {
        "status": "success" if not errors else "partial_success",
        "plan_id": plan.plan_id,
        "target_folder": target_folder,
        "total_actions": len(plan.actions),
        "executed_count": executed_count,
        "errors": errors,
    }
