"""
In-memory repository store with SQLite persistence for scan history.
No external database required.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import networkx as nx

from .scanner import scan_zip_archive, scan_directory
from .graph import (
    build_graph, get_graph_data, find_circular_dependencies,
    compute_impact, compute_risk_score, find_path_to_changed,
    get_architecture_insights, compute_betweenness_centrality,
    get_cyclic_nodes,
)
from ..models.schemas import (
    FileInfo, GraphData, ImpactSummary, ImpactedFile,
    ModuleCategory, RiskLevel, ArchitectureInsights, ArchitectureInsight,
    RepositoryInfo, RepositoryListItem, TestRecommendation,
)

logger = logging.getLogger(__name__)

DB_PATH = Path(os.environ.get("PATCHPILOT_DB", "patchpilot.db"))

# ---------------------------------------------------------------------------
# In-memory cache
# Each entry: repo_id -> {file_infos, graph, graph_data, cycles, centrality}
#
# Thread-safety contract:
#   - Each repo_id has its own threading.Lock in _REPO_LOCKS.
#   - process_zip_upload generates a fresh UUID on every call, so two concurrent
#     uploads can never collide; no lock needed during the write phase there.
#   - load_demo_repository uses a fixed repo_id ("demo-patchpilot"), so it
#     acquires the per-id lock to prevent two threads from scanning the demo
#     simultaneously and racing on the cache slot.
#   - Reads (_CACHE[repo_id]["graph"] etc.) are safe once the slot is fully
#     written, because Python dict[key] = value is atomic at the C level and
#     the slot is only published after all computation is complete.
#   - _REPO_LOCKS is itself a plain dict; modifications happen only in
#     _get_or_create_lock which is called from the main thread or from within
#     a per-repo lock, so there is no double-creation race.
# ---------------------------------------------------------------------------
_CACHE: Dict[str, dict] = {}

# Per-repository threading locks (safe to use from run_in_threadpool).
_REPO_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_META_LOCK = threading.Lock()   # guards mutations to _REPO_LOCKS itself


def _get_or_create_lock(repo_id: str) -> threading.Lock:
    """Return (or create) the threading.Lock for a given repo_id.

    Uses a meta-lock so that two threads creating a lock for the same id
    simultaneously always get the same Lock object back.
    """
    with _LOCKS_META_LOCK:
        if repo_id not in _REPO_LOCKS:
            _REPO_LOCKS[repo_id] = threading.Lock()
        return _REPO_LOCKS[repo_id]


def _get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS repositories (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            branch TEXT DEFAULT 'main',
            scan_timestamp TEXT,
            total_files INTEGER DEFAULT 0,
            total_modules INTEGER DEFAULT 0,
            total_dependencies INTEGER DEFAULT 0,
            test_file_count INTEGER DEFAULT 0,
            circular_dep_count INTEGER DEFAULT 0,
            is_demo INTEGER DEFAULT 0,
            source_type TEXT DEFAULT 'zip',
            created_at TEXT
        )
    """)
    conn.commit()
    return conn


def _repo_to_info(row: sqlite3.Row) -> RepositoryInfo:
    return RepositoryInfo(
        id=row["id"],
        name=row["name"],
        branch=row["branch"],
        scan_timestamp=row["scan_timestamp"],
        total_files=row["total_files"],
        total_modules=row["total_modules"],
        total_dependencies=row["total_dependencies"],
        test_file_count=row["test_file_count"],
        circular_dependency_count=row["circular_dep_count"],
        is_demo=bool(row["is_demo"]),
        source_type=row["source_type"],
    )


def list_repositories() -> List[RepositoryListItem]:
    conn = _get_db()
    rows = conn.execute("SELECT * FROM repositories ORDER BY created_at DESC").fetchall()
    conn.close()
    return [
        RepositoryListItem(
            id=r["id"],
            name=r["name"],
            scan_timestamp=r["scan_timestamp"],
            total_files=r["total_files"],
            is_demo=bool(r["is_demo"]),
        ) for r in rows
    ]


def get_repository(repo_id: str) -> Optional[RepositoryInfo]:
    conn = _get_db()
    row = conn.execute("SELECT * FROM repositories WHERE id = ?", (repo_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return _repo_to_info(row)


def _save_repository(info: RepositoryInfo) -> None:
    conn = _get_db()
    conn.execute("""
        INSERT OR REPLACE INTO repositories
        (id, name, branch, scan_timestamp, total_files, total_modules,
         total_dependencies, test_file_count, circular_dep_count,
         is_demo, source_type, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        info.id, info.name, info.branch, info.scan_timestamp,
        info.total_files, info.total_modules, info.total_dependencies,
        info.test_file_count, info.circular_dependency_count,
        1 if info.is_demo else 0, info.source_type,
        datetime.now(timezone.utc).isoformat(),
    ))
    conn.commit()
    conn.close()


def process_zip_upload(zip_bytes: bytes, filename: str) -> RepositoryInfo:
    """Scan a ZIP archive and persist the repository."""
    repo_id = str(uuid.uuid4())
    name = Path(filename).stem

    # Scan
    file_infos = scan_zip_archive(zip_bytes)
    if not file_infos:
        raise ValueError("No analyzable source files found in archive.")

    # Build graph
    G = build_graph(file_infos)
    graph_data = get_graph_data(G, file_infos)
    cycles = find_circular_dependencies(G)
    # Compute centrality once here; reused for all /impact calls on this repo
    centrality = compute_betweenness_centrality(G)
    # Compute ALL cyclic nodes (not just representative paths) for accurate risk scoring
    cyclic_nodes = get_cyclic_nodes(G)

    # Write to cache atomically — only after all computation succeeds
    _CACHE[repo_id] = {
        "file_infos": file_infos,
        "graph": G,
        "graph_data": graph_data,
        "cycles": cycles,
        "centrality": centrality,
        "cyclic_nodes": cyclic_nodes,
    }

    test_count = sum(1 for f in file_infos.values() if f.is_test)
    unique_dirs = len(set(str(Path(f.path).parent) for f in file_infos.values()))

    info = RepositoryInfo(
        id=repo_id,
        name=name,
        branch="main",
        scan_timestamp=datetime.now(timezone.utc).isoformat(),
        total_files=len(file_infos),
        total_modules=unique_dirs,
        total_dependencies=len(graph_data.edges),
        test_file_count=test_count,
        circular_dependency_count=len(cycles),
        is_demo=False,
        source_type="zip",
    )
    _save_repository(info)
    return info


def load_demo_repository() -> RepositoryInfo:
    """Load the built-in demo repository from disk.

    Uses a per-id threading.Lock so that two threads cannot scan the demo
    simultaneously and race on the shared "demo-patchpilot" cache slot.
    """
    repo_id = "demo-patchpilot"
    lock = _get_or_create_lock(repo_id)

    with lock:
        # Re-check inside the lock — another thread may have populated it
        # while we were waiting.
        conn = _get_db()
        row = conn.execute("SELECT * FROM repositories WHERE is_demo = 1").fetchone()
        conn.close()

        if row and repo_id in _CACHE:
            return _repo_to_info(row)

        demo_path = Path(__file__).parent.parent.parent.parent / "demo-repo"
        if not demo_path.exists():
            raise FileNotFoundError(f"Demo repository not found at {demo_path}")

        file_infos = scan_directory(str(demo_path))
        if not file_infos:
            raise ValueError("Demo repository scan returned no files.")

        G = build_graph(file_infos)
        graph_data = get_graph_data(G, file_infos)
        cycles = find_circular_dependencies(G)
        centrality = compute_betweenness_centrality(G)
        cyclic_nodes = get_cyclic_nodes(G)

        # Write slot atomically after all computation succeeds
        _CACHE[repo_id] = {
            "file_infos": file_infos,
            "graph": G,
            "graph_data": graph_data,
            "cycles": cycles,
            "centrality": centrality,
            "cyclic_nodes": cyclic_nodes,
        }

        test_count = sum(1 for f in file_infos.values() if f.is_test)
        unique_dirs = len(set(str(Path(f.path).parent) for f in file_infos.values()))

        info = RepositoryInfo(
            id=repo_id,
            name="patchpilot-demo",
            branch="main",
            scan_timestamp=datetime.now(timezone.utc).isoformat(),
            total_files=len(file_infos),
            total_modules=unique_dirs,
            total_dependencies=len(graph_data.edges),
            test_file_count=test_count,
            circular_dependency_count=len(cycles),
            is_demo=True,
            source_type="demo",
        )
        _save_repository(info)
        return info


def get_graph(repo_id: str) -> Optional[GraphData]:
    if repo_id not in _CACHE:
        return None
    return _CACHE[repo_id]["graph_data"]


def get_file(repo_id: str, file_id: str) -> Optional[FileInfo]:
    if repo_id not in _CACHE:
        return None
    return _CACHE[repo_id]["file_infos"].get(file_id)


def get_all_files(repo_id: str) -> Dict[str, FileInfo]:
    if repo_id not in _CACHE:
        return {}
    return _CACHE[repo_id]["file_infos"]


def compute_impact_analysis(repo_id: str, file_id: str) -> Optional[ImpactSummary]:
    if repo_id not in _CACHE:
        return None

    cache = _CACHE[repo_id]
    G: nx.DiGraph = cache["graph"]
    file_infos: Dict[str, FileInfo] = cache["file_infos"]
    cycles = cache["cycles"]
    centrality = cache.get("centrality", {})
    cyclic_nodes = cache.get("cyclic_nodes")

    if file_id not in file_infos:
        return None

    changed_info = file_infos[file_id]
    directly, transitively = compute_impact(G, file_id)

    # Classify tests
    related_test_ids: set = set()
    for fid in list(directly) + list(transitively) + [file_id]:
        # Find tests that import this file
        for t_id, t_info in file_infos.items():
            if t_info.is_test and fid in t_info.imports:
                related_test_ids.add(t_id)

    def make_impacted(fid: str, impact_type: str, depth: int) -> ImpactedFile:
        info = file_infos.get(fid)
        path = find_path_to_changed(G, file_id, fid)
        return ImpactedFile(
            file_id=fid,
            path=fid,
            name=info.name if info else fid,
            category=info.category if info else ModuleCategory.unknown,
            impact_type=impact_type,
            depth=depth,
            dependency_path=path,
        )

    directly_affected = [make_impacted(fid, "direct", depth) for fid, depth in sorted(directly.items()) if fid not in related_test_ids]
    indirectly_affected = [make_impacted(fid, "indirect", depth) for fid, depth in sorted(transitively.items()) if fid not in related_test_ids]
    related_tests = [make_impacted(fid, "test", 1) for fid in sorted(related_test_ids)]

    # Compute risk
    score, explanation = compute_risk_score(
        G, file_id, directly, transitively, related_test_ids, cycles,
        centrality_cache=centrality,
        cyclic_nodes=cyclic_nodes,
    )
    risk_level_map = {"Low": RiskLevel.low, "Medium": RiskLevel.medium, "High": RiskLevel.high, "Critical": RiskLevel.critical}
    if score < 20:
        risk_level = RiskLevel.low
    elif score < 45:
        risk_level = RiskLevel.medium
    elif score < 70:
        risk_level = RiskLevel.high
    else:
        risk_level = RiskLevel.critical

    # Test recommendations
    recs: List[TestRecommendation] = []
    for t_id in sorted(related_test_ids):
        t_info = file_infos.get(t_id)
        if not t_info:
            continue
        covers = [imp for imp in t_info.imports if imp in file_infos]
        priority = "high" if file_id in t_info.imports else "medium"
        recs.append(TestRecommendation(
            test_file_id=t_id,
            test_path=t_id,
            test_name=t_info.name,
            reason=f"Tests module(s) in the affected dependency chain: {', '.join(Path(c).name for c in covers[:3])}",
            priority=priority,
            covers_files=covers,
        ))

    # Also recommend tests for directly affected files
    for fid in sorted(directly):
        if fid in related_test_ids:
            continue
        f_info = file_infos.get(fid)
        if not f_info:
            continue
        # Find any test that imports this directly affected file
        for t_id, t_info in file_infos.items():
            if t_info.is_test and fid in t_info.imports and t_id not in [r.test_file_id for r in recs]:
                recs.append(TestRecommendation(
                    test_file_id=t_id,
                    test_path=t_id,
                    test_name=t_info.name,
                    reason=f"Tests {f_info.name}, which is directly affected by the change",
                    priority="medium",
                    covers_files=[fid],
                ))

    max_depth = max((f.depth for f in directly_affected + indirectly_affected), default=0)

    return ImpactSummary(
        changed_file_id=file_id,
        changed_file_path=changed_info.path,
        directly_affected=directly_affected,
        indirectly_affected=indirectly_affected,
        related_tests=related_tests,
        test_recommendations=recs,
        total_affected=len(directly) + len(transitively),
        max_depth=max_depth,
        risk_level=risk_level,
        risk_score=score,
        risk_explanation=explanation,
    )


def get_insights(repo_id: str) -> Optional[ArchitectureInsights]:
    if repo_id not in _CACHE:
        return None

    cache = _CACHE[repo_id]
    G: nx.DiGraph = cache["graph"]
    file_infos: Dict[str, FileInfo] = cache["file_infos"]
    cycles = cache["cycles"]

    raw_insights = get_architecture_insights(G, file_infos, cycles)
    parsed = []
    critical_count = 0
    warning_count = 0
    for r in raw_insights:
        severity = r["severity"]
        if severity == "critical":
            critical_count += 1
        elif severity == "warning":
            warning_count += 1
        parsed.append(ArchitectureInsight(**r))

    total = len(parsed)
    if critical_count > 0:
        summary = f"{total} architecture issue(s) found: {critical_count} critical, {warning_count} warnings. Immediate attention recommended."
    elif warning_count > 0:
        summary = f"{total} architecture issue(s) found: {warning_count} warnings. Review recommended."
    else:
        summary = f"{total} informational note(s). No critical issues detected."

    return ArchitectureInsights(
        insights=parsed,
        summary=summary,
        total_issues=total,
        critical_count=critical_count,
        warning_count=warning_count,
    )


def reload_cache_from_db() -> None:
    """On startup, reload any existing repositories by rescanning stored metadata."""
    # We only have metadata in SQLite — actual graph data lives in memory.
    # On restart, users need to re-upload. The demo is auto-loaded.
    pass
