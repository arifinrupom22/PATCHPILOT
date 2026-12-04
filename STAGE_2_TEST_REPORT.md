# STAGE 2 TEST REPORT

**Date:** 2026-12-04
**Environment:** Windows (Git Bash), Python 3.11.9, pytest 9.2.0, Node/npm for the frontend
**Working directories:** `backend/` and `frontend/`

---

## 1. Tests Actually Executed

| # | Command (cwd) | Exit | Result |
|---|---------------|------|--------|
| 1 | `python -m pytest tests/ -q --tb=short` (`backend/`) — audit baseline, before any change | 0 | **112 passed**, 2 warnings |
| 2 | `npx tsc --noEmit -p tsconfig.json` (`frontend/`) — before any change | 0 | no type errors |
| 3 | `npm run build` (`frontend/`) — before any change | 0 | 1950 modules transformed, `dist/` emitted |
| 4 | `python -m pytest tests/ -q --tb=short` (`backend/`) — after the fix | 0 | **119 passed**, 2 warnings |
| 5 | `python -m pytest tests/test_scanner.py::TestPythonAbsoluteImportsInScan tests/test_integration.py::TestIntegrationFixture::test_absolute_python_imports_create_graph_edges -v` (`backend/`) | 0 | **7 passed** |
| 6 | `python -m pytest <file> --collect-only -q` per test file (`backend/`) | 0 | api 14, graph 26, scanner 66, integration 13 |

No test was skipped, xfailed, deselected or modified to pass.

---

## 2. Full Suite Result (after changes)

```
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0
rootdir: E:\PATCHPILOT (2)\PATCHPILOT\PATCHPILOT\backend
plugins: anyio-4.16.0, asyncio-1.5.0

........................................................................ [ 60%]
...............................................                          [100%]

119 passed, 2 warnings in 4.48s
```

Warnings (pre-existing, unchanged):

1. `PytestDeprecationWarning`: `asyncio_default_fixture_loop_scope` unset (pytest-asyncio).
2. `StarletteDeprecationWarning`: `httpx` with `starlette.testclient` deprecated.
3. `PytestReturnNotNoneWarning`: `tests/test_api.py::test_upload_valid_zip` returns a string.

---

## 3. Test Distribution

| File | Tests | Content |
|------|-------|---------|
| `tests/test_api.py` | 14 | API/integration endpoints |
| `tests/test_graph.py` | 26 | Graph build, BFS depth (1/2/3, shortest path, cycle), cycles (simple/complex/self/multiple/deterministic), paths, risk score |
| `tests/test_scanner.py` | 66 | TS/JS import + export extraction, Python extraction, classification, relative/alias/absolute resolution, duplicate filenames, ZIP scanner security, new absolute-Python scan tests |
| `tests/test_integration.py` | 13 | End-to-end fixture-repo pipeline, + new absolute-import graph test |
| **Total** | **119** | |

Compared with the 112-test audit baseline: **+7 tests**, none removed.

---

## 4. New Tests Added in This Run

All passed (7/7), verified individually:

```
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_absolute_module_import_resolved PASSED
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_absolute_nested_package_import_resolved PASSED
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_absolute_package_import_resolves_to_init PASSED
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_external_python_import_not_resolved PASSED
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_absolute_import_never_matches_by_basename PASSED
tests/test_scanner.py::TestPythonAbsoluteImportsInScan::test_scan_directory_absolute_python_import PASSED
tests/test_integration.py::TestIntegrationFixture::test_absolute_python_imports_create_graph_edges PASSED
```

What each asserts:

| Test | Assertion |
|------|-----------|
| `test_absolute_module_import_resolved` | `from src.utils import helper` creates an edge to `src/utils.py` |
| `test_absolute_nested_package_import_resolved` | nested package dotted path maps to `app/data/database.py` |
| `test_absolute_package_import_resolves_to_init` | `import mypackage` → `mypackage/__init__.py` |
| `test_external_python_import_not_resolved` | `os`/`requests` produce no edges; relative import still resolves |
| `test_absolute_import_never_matches_by_basename` | ambiguous `utils` resolves to nothing, never by basename |
| `test_scan_directory_absolute_python_import` | the directory scanner behaves the same |
| `test_absolute_python_imports_create_graph_edges` | absolute imports create graph edges and yield impact depth 1 (direct) and 2 (indirect) |

---

## 5. TypeScript and Build Verification

**Type-check (executed):**

```
frontend> npx tsc --noEmit -p tsconfig.json
TSC_EXIT=0
```

**Production build (executed):**

```
> patchpilot-frontend@1.0.0 build
> tsc && vite build

vite v5.4.21 building for production...
✓ 1950 modules transformed.
dist/index.html                   0.89 kB │ gzip:   0.51 kB
dist/assets/index-CIZeZro3.css   26.50 kB │ gzip:   5.72 kB
dist/assets/index-D-ST8DpN.js   860.01 kB │ gzip: 272.41 kB
✓ built in 15.35s
BUILD_EXIT=0
```

Note: a Vite chunk-size warning (>500 kB) is emitted. It is informational and pre-existing;
the build succeeds.

Both frontend checks were run against the unchanged frontend (this run only changed backend
files and Markdown reports), so they were not re-run after the backend edit.

---

## 6. Tests Not Executed

| Item | Why |
|------|-----|
| Frontend unit/interaction tests | The project has no frontend test runner configured; none exist to run |
| Browser/manual UI checks | Outside Stage 2 scope and not requested |
| Re-run of `tsc`/`npm run build` after the backend edit | Frontend was untouched by the edit; both already passed in this run |
| Stage 3 tests | Stage 3 not started |

---

## 7. Honest Limitations of This Report

- 119 tests were **actually executed** — 126 counting the separate 7-test selection run —
  and all passed with exit code 0.
- No database migrations, deployments, commits or pushes were performed.
- The passing API tests use FastAPI's in-process `TestClient`; they exercise the application
  code, not a deployed server.
