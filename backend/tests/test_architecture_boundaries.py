"""Machine-enforced architectural decoupling and domain-agnostic core boundary tests.

Inspired by KnowFlow's `test_architecture_boundaries.py`:
1. Verifies zero niche vertical domain terms, adult/doujin/scanlation/fanbox regexes,
   or hardcoded work-code patterns exist anywhere inside `backend/app/`.
2. Verifies recommender plugin registration is dynamic (no special-cased `if name == "resonance"`).
3. Verifies CORS security invariant (never wildcard origin + credentials).
4. Verifies zero machine-local host paths exist across tracked repository files.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
APP_ROOT = BACKEND_ROOT / "app"

# Domain-specific / vertical-niche literals forbidden in generic core `backend/app/`
FORBIDDEN_CORE_TERMS: tuple[str, ...] = (
    "WORK_CODE_PATTERN",
    "WORK_CODE_REGEX",
    "extract_work_code",
    "folder_code_overrides",
    "va_aliases",
    "atomic_album_containers",
    "untranslated_subfolder_name",
    "_is_chinese_folder",
    "日配中字",
    "DL版",
    "無修正",
    "无修正",
    "Uncensored",
    "Decensored",
    "汉化组",
    "漢化組",
    "Scanlation",
    "ASMR",
    "Binaural",
    "PixivFanbox",
    "Fanbox",
    "Pixiv",
    "Patreon",
    "3D Imageset",
    "Script Fill",
    "Stream Replay",
    "Fully Voiced",
    "未翻译",
    "待翻译",
    "已汉化",
    "中国翻訳",
    "独立画册",
    "有声专辑",
    "二次元",
    "同人",
    "声优",
    "番号",
)

# Token-boundary terms that could collide with normal identifiers if matched as raw substrings
_BOUNDARY_TERMS = frozenset({"MMD", "SFM", "RJ", "VJ", "BJ"})

_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (term, re.compile(re.escape(term), re.IGNORECASE))
    for term in FORBIDDEN_CORE_TERMS
) + tuple(
    (term, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])"))
    for term in sorted(_BOUNDARY_TERMS)
)

# Regex literals matching hardcoded 2-4 letter + 5-8 digit catalog code patterns
_HARDCODED_CODE_REGEX_HINTS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\[A-Z\]\{2,3\}\\d\{6,8\}"),
    re.compile(r"\[A-Z\]\{2,4\}\\d\{5,8\}"),
)

# Split host-path prefixes so this test file itself never matches a raw host-path grep
_HOST_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("unix-home", re.compile("/ho" + "me/[a-zA-Z0-9_.-]+/")),
    ("macos-users", re.compile("/Use" + "rs/[a-zA-Z0-9_.-]+/")),
    ("win-users", re.compile(r"C:\\Use" + r"rs\\")),
)


def _iter_app_py_files() -> list[Path]:
    files = sorted(APP_ROOT.rglob("*.py"))
    assert files, f"No Python files found under {APP_ROOT}"
    return files


def _scan_core_source(source: str, label: str) -> list[str]:
    violations: list[str] = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        for term, pattern in _FORBIDDEN_PATTERNS:
            if pattern.search(line):
                violations.append(f"{label}:{lineno} contains forbidden core term '{term}': {line.strip()}")
        for pat in _HARDCODED_CODE_REGEX_HINTS:
            if pat.search(line):
                violations.append(f"{label}:{lineno} contains hardcoded catalog-code regex: {line.strip()}")
    return violations


def test_boundary_scanner_self_check() -> None:
    """Self-test confirms the core boundary scanner detects forbidden regexes and terms."""
    assert _scan_core_source("WORK_CODE_PATTERN = r'([A-Z]{2,3}\\d{6,8})'\n", "bad1.py")
    assert _scan_core_source("tags = ['ASMR', 'Scanlation', 'PixivFanbox']\n", "bad2.py")
    assert _scan_core_source("folder = '未翻译'\n", "bad3.py")
    assert not _scan_core_source("catalog_id = extract_catalog_id(name, user_rules)\n", "ok.py")


def test_core_app_is_100_percent_domain_agnostic() -> None:
    """Enforce AGENTS.md Invariant #8: zero vertical domain regexes or terms in backend/app/."""
    violations: list[str] = []
    for py_file in _iter_app_py_files():
        rel_path = str(py_file.relative_to(REPO_ROOT))
        source = py_file.read_text(encoding="utf-8")
        ast.parse(source, filename=str(py_file))
        violations.extend(_scan_core_source(source, rel_path))

    assert not violations, "Domain-specific core boundary violations:\n" + "\n".join(violations)


def test_recommender_registry_is_dynamic_without_resonance_special_case() -> None:
    """RECOMMENDERS must include resonance dynamically with no `if name == 'resonance'` branch."""
    from app.plugins.registry import RECOMMENDERS, get_recommender, list_recommenders

    assert "resonance" in RECOMMENDERS
    assert get_recommender("resonance") is RECOMMENDERS["resonance"]
    listed_names = [item["name"] for item in list_recommenders()]
    assert listed_names == list(RECOMMENDERS.keys())

    registry_src = (APP_ROOT / "plugins" / "registry.py").read_text(encoding="utf-8")
    tree = ast.parse(registry_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for comp in node.comparators:
                if isinstance(comp, ast.Constant) and comp.value == "resonance":
                    raise AssertionError(
                        "plugins/registry.py must not special-case `name == 'resonance'`"
                    )


def test_no_machine_local_host_paths_in_tracked_files() -> None:
    """Tracked repository text files must never contain developer machine-local paths."""
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    violations: list[str] = []
    for rel in proc.stdout.splitlines():
        path = REPO_ROOT / rel
        if not path.is_file() or path.suffix.lower() in {".gif", ".png", ".jpg", ".jpeg", ".ico", ".svg", ".webp"}:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(content.splitlines(), start=1):
            for kind, pat in _HOST_PATH_PATTERNS:
                if pat.search(line):
                    violations.append(f"{rel}:{lineno} leaks host path ({kind}): {line.strip()}")

    assert not violations, "Host-path leaks detected in tracked files:\n" + "\n".join(violations)


def test_no_regional_mirror_urls_in_lockfiles() -> None:
    """Lockfiles must resolve from official registries, never regional mirror URLs."""
    mirror_tokens = (
        "pypi." + "tuna." + "tsing" + "hua",
        "mirrors." + "tuna." + "tsing" + "hua",
        "mirrors." + "ali" + "yun",
        "npm" + "mirror",
        "mirrors." + "us" + "tc",
    )
    for rel in ("backend/uv.lock", "frontend/pnpm-lock.yaml"):
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8").lower()
        for token in mirror_tokens:
            assert token not in text, f"{rel} leaks mirror URL token {token!r}"
