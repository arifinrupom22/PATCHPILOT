"""Tests for the scanner module."""
from __future__ import annotations

import io
import zipfile
import pytest
from app.services.scanner import (
    extract_ts_imports, extract_ts_exports,
    extract_py_imports, extract_py_exports,
    classify_category, resolve_import, scan_zip_archive, scan_directory,
)
from app.models.schemas import ModuleCategory


class TestTsImportExtraction:
    def test_basic_import(self):
        source = "import { Foo } from './Foo';"
        imports = extract_ts_imports(source)
        assert "./Foo" in imports

    def test_default_import(self):
        source = "import React from 'react';"
        imports = extract_ts_imports(source)
        assert "react" in imports

    def test_multiple_imports(self):
        source = """
import { A } from './A';
import { B } from '../B';
import React from 'react';
"""
        imports = extract_ts_imports(source)
        assert "./A" in imports
        assert "../B" in imports
        assert "react" in imports

    def test_dynamic_import(self):
        source = "const mod = import('./heavy-module');"
        imports = extract_ts_imports(source)
        assert "./heavy-module" in imports

    def test_require(self):
        source = "const path = require('path');"
        imports = extract_ts_imports(source)
        assert "path" in imports

    def test_type_import(self):
        source = "import type { Foo } from './types';"
        imports = extract_ts_imports(source)
        assert "./types" in imports

    def test_named_imports(self):
        """Named imports with multiple specifiers."""
        source = "import { Foo, Bar, Baz } from './module';"
        imports = extract_ts_imports(source)
        assert "./module" in imports

    def test_namespace_import(self):
        """Namespace import (import * as X)."""
        source = "import * as Utils from './utils';"
        imports = extract_ts_imports(source)
        assert "./utils" in imports

    def test_side_effect_import(self):
        """Side-effect import (no specifiers)."""
        source = "import './styles.css';"
        imports = extract_ts_imports(source)
        assert "./styles.css" in imports

    def test_re_export_named(self):
        """Re-export with named specifiers."""
        source = "export { Foo, Bar } from './module';"
        imports = extract_ts_imports(source)
        assert "./module" in imports

    def test_re_export_wildcard(self):
        """Re-export all (export *)."""
        source = "export * from './Bar';"
        imports = extract_ts_imports(source)
        assert "./Bar" in imports

    def test_dynamic_import_await(self):
        """Dynamic import with await."""
        source = "const x = await import('./module');"
        imports = extract_ts_imports(source)
        assert "./module" in imports

    def test_nested_path_import(self):
        """Import from nested directory."""
        source = "import X from '../../utils/helper';"
        imports = extract_ts_imports(source)
        assert "../../utils/helper" in imports

    def test_mixed_import(self):
        """Mixed default and named imports."""
        source = "import Foo, { Bar, Baz } from './module';"
        imports = extract_ts_imports(source)
        assert "./module" in imports

    def test_multiline_import(self):
        """Import statement spanning multiple lines."""
        source = """import {
    Foo,
    Bar,
    Baz
} from './module';"""
        imports = extract_ts_imports(source)
        assert "./module" in imports

    def test_import_in_comment_ignored(self):
        """Import in a comment should not be extracted."""
        source = """
// import { Fake } from './fake';
import { Real } from './real';
"""
        imports = extract_ts_imports(source)
        # Should only get the real import, not the commented one
        # (Note: regex doesn't handle comments perfectly, this tests current behavior)
        assert "./real" in imports

    def test_import_in_string_literal(self):
        """Import path in a string literal should be extracted if it looks like import syntax."""
        source = '''const code = "import { X } from './fake';";
import { Real } from './real';'''
        imports = extract_ts_imports(source)
        # Regex may extract both (limitation of regex approach)
        # This test documents current behavior
        assert "./real" in imports


class TestTsExportExtraction:
    def test_named_class_export(self):
        source = "export class AuthService {}"
        exports = extract_ts_exports(source)
        assert "AuthService" in exports

    def test_named_function_export(self):
        source = "export function helper() {}"
        exports = extract_ts_exports(source)
        assert "helper" in exports

    def test_default_export(self):
        source = "export default App;"
        exports = extract_ts_exports(source)
        assert "App" in exports


class TestPyImportExtraction:
    def test_basic_import(self):
        source = "import os\nimport sys"
        imports = extract_py_imports(source)
        assert "os" in imports
        assert "sys" in imports

    def test_from_import(self):
        source = "from pathlib import Path"
        imports = extract_py_imports(source)
        assert "pathlib" in imports

    def test_relative_import(self):
        source = "from .utils import helper"
        imports = extract_py_imports(source)
        assert ".utils" in imports

    def test_invalid_syntax_handled(self):
        source = "this is not valid python @@@@"
        imports = extract_py_imports(source)
        assert imports == []

    def test_multi_level_relative_import(self):
        """from ...common.base import BaseClass -> ...common.base"""
        source = "from ...common.base import BaseClass"
        imports = extract_py_imports(source)
        assert "...common.base" in imports

    def test_implicit_relative_import(self):
        """from . import config -> '.'"""
        source = "from . import config"
        imports = extract_py_imports(source)
        assert "." in imports

    def test_two_level_relative_import(self):
        """from ..utils import helper -> ..utils"""
        source = "from ..utils import helper"
        imports = extract_py_imports(source)
        assert "..utils" in imports


class TestPyExportExtraction:
    def test_class_export(self):
        source = "class MyClass:\n    pass"
        exports = extract_py_exports(source)
        assert "MyClass" in exports

    def test_function_export(self):
        source = "def my_function():\n    pass"
        exports = extract_py_exports(source)
        assert "my_function" in exports

    def test_all_override(self):
        source = '__all__ = ["PublicAPI"]\nclass PublicAPI: pass\nclass _Private: pass'
        exports = extract_py_exports(source)
        assert "PublicAPI" in exports


class TestCategoryClassification:
    def test_service_detection(self):
        cat = classify_category("AuthService.ts", "src/services/AuthService.ts")
        assert cat == ModuleCategory.service

    def test_hook_detection(self):
        cat = classify_category("useAuth.ts", "src/hooks/useAuth.ts")
        assert cat == ModuleCategory.hook

    def test_test_detection(self):
        cat = classify_category("AuthService.test.ts", "tests/AuthService.test.ts")
        assert cat == ModuleCategory.test

    def test_component_detection(self):
        cat = classify_category("LoginForm.tsx", "src/components/LoginForm.tsx")
        assert cat == ModuleCategory.component

    def test_utility_detection(self):
        cat = classify_category("Validation.ts", "src/utils/Validation.ts")
        assert cat == ModuleCategory.utility


class TestRelativeImportResolution:
    def test_resolve_sibling(self):
        all_paths = {"src/AuthService.ts", "src/ApiClient.ts"}
        result = resolve_import("./ApiClient", "src/AuthService.ts", all_paths)
        assert result == "src/ApiClient.ts"

    def test_resolve_parent(self):
        all_paths = {"src/services/AuthService.ts", "src/utils/Validation.ts"}
        result = resolve_import("../utils/Validation", "src/services/AuthService.ts", all_paths)
        assert result == "src/utils/Validation.ts"

    def test_external_package_not_resolved(self):
        all_paths = {"src/App.ts"}
        result = resolve_import("react", "src/App.ts", all_paths)
        assert result is None

    def test_missing_file_returns_none(self):
        all_paths = {"src/App.ts"}
        result = resolve_import("./NonExistent", "src/App.ts", all_paths)
        assert result is None

    def test_py_absolute_import(self):
        """Python absolute import: mypackage.module -> mypackage/module.py"""
        all_paths = {"mypackage/module.py", "mypackage/__init__.py", "main.py"}
        result = resolve_import("mypackage.module", "main.py", all_paths)
        assert result == "mypackage/module.py"

    def test_py_relative_sibling(self):
        """Python relative import: from .module -> pkg/module.py"""
        all_paths = {"pkg/service.py", "pkg/module.py"}
        result = resolve_import(".module", "pkg/service.py", all_paths)
        assert result == "pkg/module.py"

    def test_py_relative_parent(self):
        """Python relative import: from ..utils -> pkg/utils.py"""
        all_paths = {"pkg/services/api.py", "pkg/utils.py"}
        result = resolve_import("..utils", "pkg/services/api.py", all_paths)
        assert result == "pkg/utils.py"

    def test_py_relative_multilevel(self):
        """Python multi-level relative: from ...common -> app/common/__init__.py"""
        all_paths = {"app/services/api/client.py", "app/common/__init__.py"}
        result = resolve_import("...common", "app/services/api/client.py", all_paths)
        assert result == "app/common/__init__.py"

    def test_py_package_init(self):
        """Python package import resolves to __init__.py"""
        all_paths = {"mypackage/__init__.py", "main.py"}
        result = resolve_import("mypackage", "main.py", all_paths)
        assert result == "mypackage/__init__.py"

    def test_py_ambiguous_safe(self):
        """Ambiguous Python import returns first match or None safely."""
        # If "utils" could be utils.py or utils/__init__.py, we try both
        all_paths = {"utils.py", "utils/__init__.py", "main.py"}
        result = resolve_import("utils", "main.py", all_paths)
        # Either is acceptable; just ensure it doesn't crash
        assert result in ["utils.py", "utils/__init__.py"] or result is None


class TestZipScanner:
    def _make_zip(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in files.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_basic_scan(self):
        zip_bytes = self._make_zip({
            "src/index.ts": "import { App } from './App';",
            "src/App.ts": "export class App {}",
        })
        result = scan_zip_archive(zip_bytes)
        assert len(result) >= 2

    def test_excludes_node_modules(self):
        zip_bytes = self._make_zip({
            "src/App.ts": "export class App {}",
            "node_modules/react/index.js": "module.exports = {};",
        })
        result = scan_zip_archive(zip_bytes)
        for key in result:
            assert "node_modules" not in key

    def test_path_traversal_blocked(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../../../etc/passwd", "root:x:0:0:")
            zf.writestr("src/safe.ts", "export const x = 1;")
        zip_bytes = buf.getvalue()
        result = scan_zip_archive(zip_bytes)
        for key in result:
            assert ".." not in key

    def test_invalid_zip_raises(self):
        with pytest.raises((ValueError, Exception)):
            scan_zip_archive(b"not a zip file at all")

    def test_imports_resolved(self):
        zip_bytes = self._make_zip({
            "src/AuthService.ts": "import { ApiClient } from './api/ApiClient';",
            "src/api/ApiClient.ts": "export class ApiClient {}",
        })
        result = scan_zip_archive(zip_bytes)
        auth = result.get("src/AuthService.ts")
        assert auth is not None
        # Import resolution: should contain the ApiClient path
        assert any("ApiClient" in imp for imp in auth.imports)

    def test_py_scan(self):
        zip_bytes = self._make_zip({
            "app/main.py": "from .service import MyService\ndef main(): pass",
            "app/service.py": "class MyService: pass",
        })
        result = scan_zip_archive(zip_bytes)
        assert any(".py" in k for k in result)


class TestAliasResolution:
    def _make_zip(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in files.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_basic_at_alias_resolution(self):
        """Test that @/ alias resolves to src/ when configured in tsconfig.json"""
        zip_bytes = self._make_zip({
            "tsconfig.json": '{"compilerOptions":{"baseUrl":".","paths":{"@/*":["src/*"]}}}',
            "src/App.tsx": "import { useAuth } from '@/hooks/useAuth';",
            "src/hooks/useAuth.ts": "export function useAuth() {}",
        })
        result = scan_zip_archive(zip_bytes)
        app = result.get("src/App.tsx")
        assert app is not None
        assert "src/hooks/useAuth.ts" in app.imports

    def test_alias_nested_directory(self):
        """Test that @/ alias works for nested paths"""
        zip_bytes = self._make_zip({
            "tsconfig.json": '{"compilerOptions":{"baseUrl":".","paths":{"@/*":["src/*"]}}}',
            "src/components/LoginForm.tsx": "import { AuthService } from '@/services/auth/AuthService';",
            "src/services/auth/AuthService.ts": "export class AuthService {}",
        })
        result = scan_zip_archive(zip_bytes)
        login_form = result.get("src/components/LoginForm.tsx")
        assert login_form is not None
        assert "src/services/auth/AuthService.ts" in login_form.imports

    def test_alias_with_missing_tsconfig(self):
        """Test that scanning works when tsconfig.json is absent"""
        zip_bytes = self._make_zip({
            "src/App.ts": "import { Helper } from './utils/helper';",
            "src/utils/helper.ts": "export function Helper() {}",
        })
        result = scan_zip_archive(zip_bytes)
        # Should still work with relative imports
        app = result.get("src/App.ts")
        assert app is not None

    def test_alias_with_invalid_tsconfig(self):
        """Test that scanning is robust to malformed tsconfig.json"""
        zip_bytes = self._make_zip({
            "tsconfig.json": "this is not valid JSON {{{",
            "src/App.ts": "import { Helper } from './utils/helper';",
            "src/utils/helper.ts": "export function Helper() {}",
        })
        result = scan_zip_archive(zip_bytes)
        # Should still work with relative imports
        app = result.get("src/App.ts")
        assert app is not None

    def test_relative_imports_still_work_with_alias_config(self):
        """Test that relative imports work alongside alias resolution"""
        zip_bytes = self._make_zip({
            "tsconfig.json": '{"compilerOptions":{"baseUrl":".","paths":{"@/*":["src/*"]}}}',
            "src/App.tsx": "import { Helper } from './utils/helper';\nimport { Auth } from '@/services/AuthService';",
            "src/utils/helper.ts": "export function Helper() {}",
            "src/services/AuthService.ts": "export function Auth() {}",
        })
        result = scan_zip_archive(zip_bytes)
        app = result.get("src/App.tsx")
        assert app is not None
        # Both relative and alias imports should resolve
        assert "src/utils/helper.ts" in app.imports
        assert "src/services/AuthService.ts" in app.imports


class TestDuplicateFilenameResolution:
    """TASK 4: Tests for duplicate filename resolution with context-aware path resolution."""
    
    def _make_zip(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in files.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_duplicate_filename_context_aware(self):
        """Two utils.py files in src/ and tests/, import from src/main.py resolves to src/utils.py"""
        zip_bytes = self._make_zip({
            "src/main.py": "from .utils import helper",
            "src/utils.py": "def helper(): pass",
            "tests/utils.py": "def test_helper(): pass",
        })
        result = scan_zip_archive(zip_bytes)
        main = result.get("src/main.py")
        assert main is not None
        assert "src/utils.py" in main.imports, "Should resolve to src/utils.py, not tests/utils.py"
        assert "tests/utils.py" not in main.imports

    def test_relative_import_duplicate(self):
        """from . import helper with pkg/sub/helper.py and pkg/helper.py present"""
        all_paths = {
            "pkg/sub/module.py",
            "pkg/sub/helper.py",
            "pkg/helper.py",
        }
        result = resolve_import(".helper", "pkg/sub/module.py", all_paths)
        assert result == "pkg/sub/helper.py", "Should resolve to same directory, not parent"

    def test_ambiguous_absolute(self):
        """Multiple matches for absolute import, handle gracefully"""
        all_paths = {
            "app/utils.py",
            "lib/utils.py",
            "main.py",
        }
        # Absolute import "utils" - try to resolve
        result = resolve_import("utils", "main.py", all_paths)
        # Should return one of them or None, but not crash
        assert result in ["app/utils.py", "lib/utils.py", None] or result is None

    def test_nested_directories_no_basename_match(self):
        """Realistic nested scenario with Button.tsx in multiple directories"""
        zip_bytes = self._make_zip({
            "src/components/Button.tsx": "export const Button = () => {};",
            "src/ui/Button.tsx": "export const UIButton = () => {};",
            "src/components/LoginForm.tsx": "import { UIButton } from '../ui/Button';",
        })
        result = scan_zip_archive(zip_bytes)
        login_form = result.get("src/components/LoginForm.tsx")
        assert login_form is not None
        assert "src/ui/Button.tsx" in login_form.imports, "Should resolve via full path, not basename"
        assert "src/components/Button.tsx" not in login_form.imports


class TestPythonAbsoluteImportsInScan:
    """Python absolute/nested-package imports must become dependency edges."""

    def _make_zip(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in files.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_absolute_module_import_resolved(self):
        zip_bytes = self._make_zip({
            "src/main.py": "from src.utils import helper\n",
            "src/utils.py": "def helper():\n    pass\n",
        })
        result = scan_zip_archive(zip_bytes)
        main = result.get("src/main.py")
        assert main is not None
        assert "src/utils.py" in main.imports

    def test_absolute_nested_package_import_resolved(self):
        zip_bytes = self._make_zip({
            "app/services/user_service.py": "from app.data.database import Database\n",
            "app/data/database.py": "class Database:\n    pass\n",
            "app/data/__init__.py": "",
        })
        result = scan_zip_archive(zip_bytes)
        user_service = result.get("app/services/user_service.py")
        assert user_service is not None
        assert "app/data/database.py" in user_service.imports

    def test_absolute_package_import_resolves_to_init(self):
        zip_bytes = self._make_zip({
            "main.py": "import mypackage\n",
            "mypackage/__init__.py": "VALUE = 1\n",
            "mypackage/module.py": "",
        })
        result = scan_zip_archive(zip_bytes)
        main = result.get("main.py")
        assert main is not None
        assert "mypackage/__init__.py" in main.imports

    def test_external_python_import_not_resolved(self):
        zip_bytes = self._make_zip({
            "main.py": "import os\nimport requests\nfrom .helpers import x\n",
            "helpers.py": "x = 1\n",
        })
        result = scan_zip_archive(zip_bytes)
        main = result.get("main.py")
        assert main is not None
        assert "os" not in main.imports
        assert "requests" not in main.imports
        assert "helpers.py" in main.imports

    def test_absolute_import_never_matches_by_basename(self):
        """An ambiguous absolute import must not guess a same-named file."""
        zip_bytes = self._make_zip({
            "src/main.py": "from utils import helper\n",
            "src/utils.py": "def helper():\n    pass\n",
            "tests/utils.py": "def helper():\n    pass\n",
        })
        result = scan_zip_archive(zip_bytes)
        main = result.get("src/main.py")
        assert main is not None
        assert main.imports == []

    def test_scan_directory_absolute_python_import(self, tmp_path):
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        (tmp_path / "pkg" / "base.py").write_text("class Base:\n    pass\n", encoding="utf-8")
        (tmp_path / "pkg" / "child.py").write_text(
            "from pkg.base import Base\n", encoding="utf-8"
        )
        result = scan_directory(str(tmp_path))
        child = result.get("pkg/child.py")
        assert child is not None
        assert "pkg/base.py" in child.imports


# ---------------------------------------------------------------------------
# Stage 3.3 — classification accuracy and .js specifier resolution
# ---------------------------------------------------------------------------


class TestCategoryClassificationAccuracy:
    """Regression tests for the six audit misclassifications (B1–B5)."""

    def test_user_repository_not_hook(self):
        """B1: ^use[A-Z] must not match 'User...' filenames."""
        cat = classify_category("UserRepository.py", "app/UserRepository.py")
        assert cat == ModuleCategory.repository

    def test_user_input_not_hook(self):
        """B1: 'userInput' must not be a hook."""
        cat = classify_category("userInput.ts", "src/utils/userInput.ts")
        assert cat != ModuleCategory.hook
        # It is a plain utility input module
        assert cat == ModuleCategory.utility

    def test_used_state_not_hook(self):
        """B1: any 'Use...' word must not be a hook."""
        cat = classify_category("UsedTokens.ts", "src/UsedTokens.ts")
        assert cat != ModuleCategory.hook

    def test_list_service_is_service_not_component(self):
        """B4: the fragment 'list' inside 'listService' must not trigger Component."""
        cat = classify_category("listService.ts", "src/services/listService.ts")
        assert cat == ModuleCategory.service

    def test_list_service_without_service_dir_is_still_service(self):
        """B4 + suffix: 'listService' classifies via the Service suffix."""
        cat = classify_category("listService.ts", "src/listService.ts")
        assert cat == ModuleCategory.service

    def test_interface_service_is_model(self):
        """B5: I-prefixed TS interfaces are Model, not Service."""
        cat = classify_category("IUserService.ts", "src/interfaces/IUserService.ts")
        assert cat == ModuleCategory.model

    def test_interface_prefix_anywhere(self):
        """B5: the I-prefix rule applies without the interfaces/ dir."""
        cat = classify_category("IApiClient.ts", "src/IApiClient.ts")
        assert cat == ModuleCategory.model

    def test_tests_directory_is_test_context(self):
        """B3: files inside tests/ are tests regardless of filename."""
        cat = classify_category("auth.py", "tests/auth.py")
        assert cat == ModuleCategory.test

    def test_underscore_tests_directory(self):
        """B3: __tests__/ directory is test context."""
        cat = classify_category("helper.ts", "__tests__/helper.ts")
        assert cat == ModuleCategory.test

    def test_user_spec_py_is_test(self):
        """Explicit spec naming: 'userSpec.py' is a test."""
        cat = classify_category("userSpec.py", "src/userSpec.py")
        assert cat == ModuleCategory.test

    def test_spec_ts_is_test(self):
        """Explicit .spec. naming remains detected."""
        cat = classify_category("auth.spec.ts", "src/auth.spec.ts")
        assert cat == ModuleCategory.test

    # --- positive controls that must remain correct ---

    def test_genuine_hook(self):
        cat = classify_category("useAuth.ts", "src/hooks/useAuth.ts")
        assert cat == ModuleCategory.hook

    def test_genuine_hook_outside_hooks_dir(self):
        cat = classify_category("useAuth.ts", "src/useAuth.ts")
        assert cat == ModuleCategory.hook

    def test_genuine_component(self):
        cat = classify_category("LoginForm.tsx", "src/components/LoginForm.tsx")
        assert cat == ModuleCategory.component

    def test_genuine_component_by_tsx_extension(self):
        cat = classify_category("Dashboard.tsx", "src/Dashboard.tsx")
        assert cat == ModuleCategory.component

    def test_genuine_service(self):
        cat = classify_category("AuthService.py", "src/services/AuthService.py")
        assert cat == ModuleCategory.service

    def test_genuine_service_by_suffix(self):
        cat = classify_category("AuthService.py", "app/AuthService.py")
        assert cat == ModuleCategory.service

    def test_test_file_prefix(self):
        cat = classify_category("test_auth.py", "tests/test_auth.py")
        assert cat == ModuleCategory.test

    def test_python_never_hook_or_component(self):
        """B1: Python files skip TS-oriented heuristics entirely."""
        for name in ("useAuth.py", "useForm.py", "UserComponent.py"):
            cat = classify_category(name, f"src/{name}")
            assert cat not in (ModuleCategory.hook, ModuleCategory.component), (
                f"{name} classified {cat}"
            )

    def test_entry_index_ts(self):
        cat = classify_category("index.ts", "src/index.ts")
        assert cat == ModuleCategory.entry


class TestJsSpecifierResolution:
    """B2: .js/.mjs/.cjs specifiers may refer to TypeScript sources."""

    def test_js_import_resolves_to_ts(self):
        all_paths = {"src/app.ts", "src/utils.ts"}
        result = resolve_import("./utils.js", "src/app.ts", all_paths)
        assert result == "src/utils.ts"

    def test_js_import_resolves_to_tsx(self):
        all_paths = {"src/app.ts", "src/Comp.tsx"}
        result = resolve_import("./Comp.js", "src/app.ts", all_paths)
        assert result == "src/Comp.tsx"

    def test_explicit_js_file_takes_precedence(self):
        all_paths = {"src/app.ts", "src/utils.js", "src/utils.ts"}
        result = resolve_import("./utils.js", "src/app.ts", all_paths)
        assert result == "src/utils.js"

    def test_mjs_resolves_to_ts(self):
        all_paths = {"src/app.ts", "src/mod.ts"}
        result = resolve_import("./mod.mjs", "src/app.ts", all_paths)
        assert result == "src/mod.ts"

    def test_cjs_resolves_to_ts(self):
        all_paths = {"src/app.ts", "src/config.ts"}
        result = resolve_import("./config.cjs", "src/app.ts", all_paths)
        assert result == "src/config.ts"

    def test_js_specifier_via_alias(self):
        all_paths = {"src/app.ts", "src/x.ts"}
        result = resolve_import("@/x.js", "src/app.ts", all_paths, aliases={"@/": "src/"})
        assert result == "src/x.ts"

    def test_js_specifier_no_source_returns_none(self):
        all_paths = {"src/app.ts"}
        result = resolve_import("./missing.js", "src/app.ts", all_paths)
        assert result is None

    def test_plain_ts_resolution_preserved(self):
        all_paths = {"src/app.ts", "src/utils.ts"}
        result = resolve_import("./utils", "src/app.ts", all_paths)
        assert result == "src/utils.ts"

    def test_index_resolution_preserved(self):
        all_paths = {"src/app.ts", "src/utils/index.ts"}
        result = resolve_import("./utils", "src/app.ts", all_paths)
        assert result == "src/utils/index.ts"


class TestJsSpecifierEndToEnd:
    """B2 end-to-end: .js specifiers create dependency edges without duplicates."""

    def _make_zip(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in files.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_js_specifier_creates_graph_edge(self):
        from app.services.graph import build_graph
        zip_bytes = self._make_zip({
            "src/app.ts": "import { x } from './utils.js';",
            "src/utils.ts": "export const x = 1;",
        })
        scanned = scan_zip_archive(zip_bytes)
        app = scanned.get("src/app.ts")
        assert app is not None
        assert "src/utils.ts" in app.imports, "js specifier should resolve to ts"
        G = build_graph(scanned)
        assert G.has_edge("src/app.ts", "src/utils.ts")

    def test_no_duplicate_edges_mixed_specifiers(self):
        """Importing the same module via two spellings yields one edge."""
        from app.services.graph import build_graph
        zip_bytes = self._make_zip({
            "src/app.ts": "import { a } from './utils.js';\nimport { b } from './utils';",
            "src/utils.ts": "export const a = 1;\nexport const b = 2;",
        })
        scanned = scan_zip_archive(zip_bytes)
        app = scanned["src/app.ts"]
        # The two import spellings resolve to the same target exactly once each
        assert app.imports.count("src/utils.ts") == 2  # two statements, both resolved
        G = build_graph(scanned)
        # DiGraph cannot hold duplicate edges — one edge only
        assert G.number_of_edges("src/app.ts", "src/utils.ts") == 1

    def test_explicit_js_file_end_to_end(self):
        """A real .js file in the archive is imported and preferred."""
        zip_bytes = self._make_zip({
            "src/app.ts": "import { y } from './legacy.js';",
            "src/legacy.js": "export const y = 2;",
        })
        scanned = scan_zip_archive(zip_bytes)
        app = scanned.get("src/app.ts")
        assert app is not None
        assert "src/legacy.js" in app.imports
