"""Integration tests for the scanner and graph analysis.

TASK 6: Integration Testing
Tests the complete pipeline with a realistic fixture repository.
"""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from app.services.scanner import scan_zip_archive
from app.services.graph import (
    build_graph, 
    find_circular_dependencies,
    compute_impact,
)


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "integration_test_repo"


def _make_zip_from_directory(directory: Path) -> bytes:
    """Create a ZIP archive from a directory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for root, dirs, files in os.walk(directory):
            # Skip __pycache__ and other build artifacts
            dirs[:] = [d for d in dirs if d not in {"__pycache__", ".pytest_cache", "node_modules"}]
            
            for file in files:
                if file.endswith((".pyc", ".pyo")):
                    continue
                file_path = Path(root) / file
                arcname = str(file_path.relative_to(directory))
                zf.write(file_path, arcname=arcname)
    return buf.getvalue()


class TestIntegrationFixture:
    """Integration tests using the fixture repository."""
    
    @pytest.fixture
    def fixture_zip(self):
        """Load the fixture repository as a ZIP file."""
        if not FIXTURE_PATH.exists():
            pytest.skip(f"Fixture directory not found: {FIXTURE_PATH}")
        return _make_zip_from_directory(FIXTURE_PATH)
    
    @pytest.fixture
    def scanned_files(self, fixture_zip):
        """Scan the fixture repository."""
        return scan_zip_archive(fixture_zip)
    
    @pytest.fixture
    def dependency_graph(self, scanned_files):
        """Build dependency graph from scanned files."""
        return build_graph(scanned_files)
    
    def test_fixture_scans_successfully(self, scanned_files):
        """Test that fixture repository scans without errors."""
        assert len(scanned_files) > 0
        # Should have both Python and TypeScript files
        py_files = [f for f in scanned_files if f.endswith(".py")]
        ts_files = [f for f in scanned_files if f.endswith((".ts", ".tsx"))]
        assert len(py_files) > 0, "Should have Python files"
        assert len(ts_files) > 0, "Should have TypeScript files"
    
    def test_graph_structure(self, dependency_graph, scanned_files):
        """Verify graph has correct nodes and edges."""
        G = dependency_graph
        # All scanned files should be nodes
        assert G.number_of_nodes() == len(scanned_files)
        # Should have edges (imports)
        assert G.number_of_edges() > 0
    
    def test_duplicate_filename_resolution(self, scanned_files):
        """Test that duplicate filenames in different directories are resolved correctly."""
        # We have:
        # - frontend/src/components/Button.tsx
        # - frontend/src/ui/Button.tsx
        # - src/utils.py
        # - tests/utils.py
        
        # LoginForm should import ui/Button.tsx, not components/Button.tsx
        login_form = scanned_files.get("frontend/src/components/LoginForm.tsx")
        if login_form:
            assert "frontend/src/ui/Button.tsx" in login_form.imports
            assert "frontend/src/components/Button.tsx" not in login_form.imports
        
        # test_auth.py should import tests/utils.py, not src/utils.py
        test_auth = scanned_files.get("tests/test_auth.py")
        if test_auth:
            assert "tests/utils.py" in test_auth.imports
            assert "src/utils.py" not in test_auth.imports
    
    def test_circular_dependencies_detected(self, dependency_graph):
        """Test that circular dependencies are detected."""
        cycles = find_circular_dependencies(dependency_graph)
        
        # We have several circular dependencies in the fixture:
        # 1. frontend/src/store/index.ts (self-reference)
        # 2. frontend/src/services/api/client.ts <-> auth.ts
        # 3. src/services/user_service.py <-> auth_service.py (via imports)
        
        assert len(cycles) > 0, "Should detect circular dependencies in fixture"
        
        # Check for self-reference
        self_refs = [c for c in cycles if len(c) == 1]
        store_self_ref = any(
            "frontend/src/store/index.ts" in c[0] 
            for c in self_refs
        )
        assert store_self_ref, "Should detect store/index.ts self-reference"
    
    def test_bfs_impact_depths(self, dependency_graph):
        """Test that BFS impact analysis produces correct depths."""
        G = dependency_graph
        
        # Find a base file with multi-level dependencies
        # src/utils.py <- src/data/database.py <- src/services/user_service.py <- src/api/auth_api.py
        
        if "src/utils.py" not in G:
            pytest.skip("src/utils.py not in graph")
        
        direct, indirect = compute_impact(G, "src/utils.py")
        
        # src/data/database.py imports src/utils.py -> depth 1
        if "src/data/database.py" in direct:
            assert direct["src/data/database.py"] == 1
        
        # Multi-level dependencies should have correct depths
        for file_id, depth in indirect.items():
            assert depth >= 2, f"{file_id} should have depth >= 2"
    
    def test_bfs_depth_correctness_simple_chain(self, scanned_files):
        """Test depth calculation on a known simple chain."""
        # validation.ts <- useAuth.ts <- LoginForm.tsx
        G = build_graph(scanned_files)
        
        if "frontend/src/utils/validation.ts" not in G:
            pytest.skip("validation.ts not in graph")
        
        direct, indirect = compute_impact(G, "frontend/src/utils/validation.ts")
        
        # useAuth imports validation -> depth 1
        if "frontend/src/hooks/useAuth.ts" in direct:
            assert direct["frontend/src/hooks/useAuth.ts"] == 1
        
        # LoginForm imports useAuth -> depth 2
        if "frontend/src/components/LoginForm.tsx" in indirect:
            assert indirect["frontend/src/components/LoginForm.tsx"] == 2
    
    def test_alias_import_resolution(self, scanned_files):
        """Test that @/ alias imports are resolved correctly."""
        # LoginForm.tsx uses @/hooks/useAuth and @/utils/validation
        login_form = scanned_files.get("frontend/src/components/LoginForm.tsx")
        if login_form:
            assert "frontend/src/hooks/useAuth.ts" in login_form.imports
            assert "frontend/src/utils/validation.ts" in login_form.imports
    
    def test_relative_vs_absolute_python_imports(self, scanned_files):
        """Test Python relative and absolute import resolution."""
        # user_service.py uses relative imports
        user_service = scanned_files.get("src/services/user_service.py")
        if user_service:
            # from ..data.database import Database
            assert "src/data/database.py" in user_service.imports
            # from ...common.base import BaseService
            assert "common/base.py" in user_service.imports
    
    def test_deterministic_results(self, fixture_zip):
        """Test that scanning the same repository produces deterministic results."""
        result1 = scan_zip_archive(fixture_zip)
        result2 = scan_zip_archive(fixture_zip)
        
        # Same number of files
        assert len(result1) == len(result2)
        
        # Same file IDs
        assert set(result1.keys()) == set(result2.keys())
        
        # Same imports for each file
        for file_id in result1:
            imports1 = set(result1[file_id].imports)
            imports2 = set(result2[file_id].imports)
            assert imports1 == imports2, f"Imports differ for {file_id}"
    
    def test_multi_level_dependency_chains(self, dependency_graph):
        """Test that deep dependency chains are tracked correctly."""
        G = dependency_graph
        
        # Find the longest path in the graph
        # We should have chains with depth 3+
        
        # Check all files for their impact
        max_depth_found = 0
        for node in G.nodes():
            direct, indirect = compute_impact(G, node)
            if indirect:
                deepest = max(indirect.values())
                max_depth_found = max(max_depth_found, deepest)
        
        # Should have at least depth 2 (B <- A <- Root)
        assert max_depth_found >= 2, f"Expected depth >= 2, got {max_depth_found}"
    
    def test_no_duplicate_affected_files(self, dependency_graph):
        """Test that impact analysis doesn't produce duplicate results."""
        G = dependency_graph
        
        for node in list(G.nodes())[:5]:  # Test first 5 nodes
            direct, indirect = compute_impact(G, node)
            
            # No overlap between direct and indirect
            assert not (set(direct.keys()) & set(indirect.keys()))
            
            # Changed file not in results
            assert node not in direct
            assert node not in indirect
    
    def test_absolute_python_imports_create_graph_edges(self):
        """Absolute Python package imports must produce dependency edges and depth."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("app/__init__.py", "")
            zf.writestr("app/data/__init__.py", "")
            zf.writestr("app/core.py", "VALUE = 1\n")
            zf.writestr("app/data/database.py", "from app.core import VALUE\n")
            zf.writestr(
                "app/services/user_service.py",
                "from app.data.database import Database\n",
            )
        scanned = scan_zip_archive(buf.getvalue())

        database = scanned.get("app/data/database.py")
        assert database is not None
        assert "app/core.py" in database.imports

        user_service = scanned.get("app/services/user_service.py")
        assert user_service is not None
        assert "app/data/database.py" in user_service.imports

        G = build_graph(scanned)
        assert G.has_edge("app/data/database.py", "app/core.py")
        direct, indirect = compute_impact(G, "app/core.py")
        assert direct.get("app/data/database.py") == 1
        assert indirect.get("app/services/user_service.py") == 2

    def test_circular_dependencies_deterministic(self, dependency_graph):
        """Test that circular dependency detection is deterministic."""
        cycles1 = find_circular_dependencies(dependency_graph)
        cycles2 = find_circular_dependencies(dependency_graph)
        
        assert len(cycles1) == len(cycles2)
        # Compare as sets since order within a cycle may vary
        cycle_sets1 = [frozenset(c) for c in cycles1]
        cycle_sets2 = [frozenset(c) for c in cycles2]
        assert cycle_sets1 == cycle_sets2
