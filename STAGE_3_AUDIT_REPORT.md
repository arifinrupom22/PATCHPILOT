# STAGE 3 — AUDIT REPORT

**Project:** PATCHPILOT — Intelligent Codebase Dependency & Change Impact Analysis
**Scope:** Planning-only audit of the current codebase (post Stage 2). No source, test or file was modified.
**Date:** 2026-12-04
**Baseline:** Stage 0 audit, Stage 1 fixes, Stage 2 scanner/graph work (commits `2c3f39c`, `068f4a4` + uncommitted Stage 2 fixes).

---

## 1. Method

This audit is based on direct inspection of the working tree, not on the README or the Kiro spec.

Inspected:

| Area | Files |
|------|-------|
| Backend entry / API | `backend/app/main.py`, `backend/app/api/routes.py`, `backend/app/models/schemas.py` |
| Backend services | `backend/app/services/scanner.py` (695 lines), `graph.py` (311), `repository.py` (381) |
| Backend tests | `backend/tests/test_api.py`, `test_graph.py`, `test_scanner.py`, `test_integration.py`, fixtures |
| Frontend shell | `frontend/src/App.tsx`, `main.tsx`, `services/api.ts`, `store/appStore.ts`, `types/api.ts`, `utils/graphUtils.ts` |
| Frontend pages | `OverviewPage`, `GraphPage`, `InspectorPage`, `ImpactPage`, `InsightsPage`, `ReportPage` |
| Frontend components | `CytoscapeGraph`, `GraphControls`, `GraphLegend`, `FileInspector`, `TopNav`, UI primitives |
| Config / deps | `frontend/package.json`, `vite.config.ts`, `tsconfig.json`, `backend/requirements.txt`, `.env.example`, `.gitignore` |
| Spec / steering | `.kiro/specs/patchpilot-requirements.md`, `.kiro/steering/architecture.md` |

Read-only measurements were run with ad-hoc `python -c` scripts against the real modules. No repository source file was edited by this audit. The three Stage 3 report files are the only new files.

I did **not** run the full pytest suite, the dev servers, or a browser in this turn. Test counts in this report are the Stage 2 verified baseline (119 passed), not a re-run.

---

## 2. Verified Current Architecture

```
React 18 + Vite + Tailwind + Zustand + Cytoscape  (frontend/src)
                │  /api proxy, axios client (frontend/src/services/api.ts)
                ▼
FastAPI (backend/app/main.py, api/routes.py)
                │
   repository.py  ── process_zip_upload / load_demo_repository
        │             ├── scanner.py  (ZIP / directory, import + export extraction)
        │             ├── graph.py    (NetworkX build, impact BFS, risk, cycles, insights)
        │             └── SQLite      (metadata only)
        ▼
   module-level `_CACHE: Dict[repo_id -> {file_infos, graph, graph_data, cycles}]`
```

### 2.1 Backend modules

| Module | Responsibility | Notes |
|--------|----------------|-------|
| `main.py` | App, CORS, lifespan pre-load of demo | 59 lines; origin list from `CORS_ORIGINS` |
| `routes.py` | 12 endpoints under `/api` | Some routes reach into the private `repo_svc._CACHE` |
| `schemas.py` | Pydantic v2 models | `DependencyEdge.kind` supports `runtime \| test \| package`; `package` is never emitted |
| `scanner.py` | ZIP + directory scanning, TS regex imports, Python AST imports, alias + relative + absolute resolution, category classification | Pure, deterministic, never executes code |
| `graph.py` | `build_graph`, `get_graph_data`, `compute_impact` (reverse BFS with depths), `find_circular_dependencies`, `compute_risk_score`, `get_architecture_insights` | All analysis in-process |
| `repository.py` | Scan orchestration, in-memory cache, SQLite metadata, impact assembly, insights assembly, test recommendations | Single source of state |

### 2.2 Endpoints actually present

| Method | Path | Response model | Notes |
|--------|------|----------------|-------|
| GET | `/api/health` | `HealthResponse` | No DB / cache check |
| GET | `/api/repositories` | `List[RepositoryListItem]` | Metadata from SQLite |
| POST | `/api/repositories/upload` | `RepositoryInfo` (201) | Full body read, synchronous scan |
| POST | `/api/repositories/demo` | `RepositoryInfo` | Fixed id `demo-patchpilot` |
| GET | `/api/repositories/{id}` | `RepositoryInfo` | |
| GET | `/api/repositories/{id}/graph` | `GraphData` | 404 unless the id is in `_CACHE` |
| GET | `/api/repositories/{id}/files` | `List[FileInfo]` | |
| GET | `/api/repositories/{id}/files/{file_id:path}` | `FileInfo` | |
| POST | `/api/repositories/{id}/impact` | `ImpactSummary` | |
| GET | `/api/repositories/{id}/insights` | `ArchitectureInsights` | |
| GET | `/api/repositories/{id}/tests/recommendations` | none | Returns `{"recommendations": [...]}` |
| GET | `/api/repositories/{id}/report` | none | Returns `ReportData` |

No `DELETE` endpoint exists, although CORS advertises `DELETE`.

### 2.3 Persistence model (verified)

* SQLite table `repositories` stores **metadata only**: id, name, branch, timestamp, counts, flags.
* `file_infos`, the NetworkX graph, graph payload and cycles live **only** in `_CACHE`.
* `reload_cache_from_db()` is a `pass` with a comment stating users must re-upload.
* `process_zip_upload` always creates a new `uuid4()` id; re-uploading the same archive creates a duplicate row.
* DB path resolution is `Path(os.environ.get("PATCHPILOT_DB", "patchpilot.db"))`, i.e. **relative to the process CWD**. The existing DB is at `backend/patchpilot.db`, so the backend must be started from `backend/` or a second database is silently created elsewhere.
* `.env` is **not loaded**: `python-dotenv` is a dependency but `main.py` never calls `load_dotenv()`, and the documented run command does not pass `--env-file`. Values in `.env` (CORS origins, DB path, API key) are ignored unless exported in the shell.

### 2.4 Frontend surfaces (verified)

Six views with no router library: Overview (hero + upload + demo), Dependency Graph (custom Cytoscape instance, explorer, inspector drawer, minimap, filters, layouts), File Inspector (file list + details), PR Impact (file list + analysis), Architecture Insights, Export Report (JSON + client-side HTML generation).

State is a single Zustand store (`appStore.ts`, 107 lines) with no persistence. `App.tsx` fetches `/repositories` on mount and stores the list, but **no component renders it**, so saved scans cannot be reopened from the UI.

---

## 3. Verified Capability Matrix

Legend: **✅ implemented and tested**, **🟡 partial**, **⚪ documented but absent**.

| Capability | Status | Evidence |
|------------|--------|----------|
| ZIP scan, exclusions, size/count limits | ✅ | `scanner.py`, `test_scanner.py` |
| TS/JS/TSX/JSX import+export extraction | 🟡 | Regex; comments/strings produce false matches (tests document the limitation but only assert the real import is present) |
| Python import extraction + relative/absolute resolution | ✅ | `extract_py_imports`, `resolve_import`, `TestPythonAbsoluteImportsInScan` |
| tsconfig `paths`/`baseUrl` aliases | 🟡 | Single shallowest tsconfig, `extends` unsupported, `baseUrl` normalized with `.strip("./")` (mangles `../`) |
| Duplicate filename resolution | ✅ | Relative-first, ambiguity unresolved by design |
| Graph build + node/edge payload | ✅ | `build_graph`, `get_graph_data` |
| Reverse-BFS impact with shortest-path depths | ✅ | `compute_impact` returns `(direct, indirect)` depth dicts |
| Risk score | 🟡 | Deterministic but betweenness recomputed per request; duplicated thresholds in two modules |
| Circular dependency detection | 🟡 | `nx.simple_cycles` enumerated eagerly and uncapped; blocks on dense graphs |
| Circular reporting / grouping | ⚪ | Only first 10 cycles rendered; no SCC grouping, no per-cycle endpoint |
| External package nodes | ⚪ | Unresolved imports are dropped in `scanner.py`; `kind="package"` never produced |
| Unresolved-import insight | ⚪ | `ArchitectureInsight.type` declares `unresolved`; nothing emits it (`graph.py` has a comment instead) |
| Test recommendations | 🟡 | Only tests that directly import the changed file or an affected file; no transitive test mapping, no run command (FR-6 asks for commands) |
| Scan history / reopen a scan | ⚪ | Metadata listed, graph/files absent after restart; no delete; no UI selector |
| Node shapes by category (FR-3) | ⚪ | `GraphPage` forces `round-rectangle`; `CATEGORY_SHAPES` is unused |
| Reports (JSON + HTML) | ✅ | Server JSON; HTML generated in the browser |
| Frontend automated tests | ⚪ | No test runner, no test files |
| AI summaries (README/.env) | ⚪ | No `GEMINI` reference anywhere in `backend/app` or `frontend/src` |

---

## 4. Measurements (read-only, this audit)

Synthetic graphs, `backend/` CWD, Python 3.11.9, NetworkX 3.3:

| Scenario | Result |
|----------|--------|
| `compute_risk_score` (contains betweenness centrality), 1,000-node chain | **2.394 s per call** |
| `nx.simple_cycles`, 60 nodes, ring + `i → 3i` cross edges | **1,254,217 cycles, 24.78 s** |
| `nx.simple_cycles`, 100 nodes, same shape | **> 45 s (timed out, no output)** |
| `nx.simple_cycles`, 1,000 nodes, chain + sparse cross edges | **> 120 s (timed out)** |
| `nx.simple_cycles`, 300-node chain (acyclic baseline) | 0.005 s, 0 cycles |

Interpretation: the cycle cost is driven by *how many simple cycles exist*, not by node count. Real repositories rarely have this density, but two-node cycles, barrel-file cycles and type-only cycles are common, and each cycle combination multiplies. The current code materialises **all** of them with `list(...)` during the upload request, with no cap and no time budget.

The 2.394 s risk-score figure directly violates **NFR-2** ("impact analysis completes within 1 s for typical repos") on a 1,000-node repository, and it is paid on **every** impact request because centrality is recomputed from scratch.

---

## 5. Findings

Each finding lists: current problem, evidence, proposed solution, files likely to change, expected benefit, implementation complexity (S ≈ ≤1 day, M ≈ 2–4 days, L ≈ 1–2 weeks), testing requirements.

### P0 — Critical

#### P0-1 — Unbounded cycle enumeration can hang and exhaust memory during a scan

**Current problem.** `find_circular_dependencies` calls `list(nx.simple_cycles(G))` and stores the entire result. Uploading a repository with a moderately cyclic import graph can block the request for minutes and allocate unbounded memory; the upload endpoint also does all of this before returning, so the client waits with no progress and no timeout.

**Evidence.** `graph.py::find_circular_dependencies`; called from `repository.py::process_zip_upload` and `load_demo_repository`. Measurements in §4: 1.25 M cycles / 24.8 s at 60 synthetic nodes, timeouts at 100 and 1,000 nodes. `RepositoryInfo.circular_dependency_count = len(cycles)` depends on the full list.

**Proposed solution.**
1. Detect cycles by **strongly connected components** (`nx.strongly_connected_components` + self-loops). SCCs are linear-time and are what users actually care about ("these N files are mutually dependent").
2. Enumerate representative simple cycles only inside cyclic SCCs, with hard caps (`max_cycles`, `max_nodes_per_cycle`) and a wall-clock budget; record truncation explicitly.
3. Report `circular_dependency_count` as the number of cyclic SCCs, and add optional fields (`total_cycles`, `truncated`, `cycle_groups[]`) without removing existing fields.
4. Compute cycles **once** at scan time and cache the grouped result alongside the graph (already partially done).

**Files likely to change:** `backend/app/services/graph.py`, `backend/app/services/repository.py`, `backend/app/models/schemas.py`, `backend/tests/test_graph.py`, `backend/tests/test_integration.py`.

**Expected benefit.** Scan time becomes bounded and predictable; no OOM; cycle insights become actionable groups instead of a truncated flat list.

**Complexity:** M.

**Testing requirements.** Dense synthetic graph completes under a fixed budget; self-loop, 2-node, 3-node, multi-SCC, overlapping-cycle and acyclic cases; determinism; assert the cap/truncation flag; regression that `circular_dependency_count >= 1` for the existing cycle fixtures.

---

#### P0-2 — All scanning and analysis runs on the event loop, so one request stalls the whole API

**Current problem.** Upload routes are declared `async def` but execute CPU-bound work synchronously: ZIP decompression, regex/AST parsing, graph build, cycle enumeration, centrality. Nothing yields. A single upload or impact request makes `/api/health` and every other request wait. `compute_risk_score` additionally recomputes betweenness centrality over the whole graph on each impact call (2.394 s at 1,000 nodes).

**Evidence.** `routes.py::upload_repository` → `repo_svc.process_zip_upload` (sync); `compute_impact` → `repo_svc.compute_impact_analysis` → `compute_risk_score` → `nx.betweenness_centrality(G, normalized=True)`; measurement in §4.

**Proposed solution.**
1. Run scan/build/impact in a worker thread (`starlette.concurrency.run_in_threadpool` / `anyio.to_thread.run_sync`) with a per-repository lock so concurrent calls cannot mutate cache inconsistently.
2. Precompute betweenness centrality **once per graph** at scan time (or lazily, memoized on the cache entry) and pass the value into `compute_risk_score`.
3. Add explicit scan budgets (file count, total uncompressed bytes, max seconds) and a clear 422/413 on breach.
4. Return a 202-style "scan accepted, poll status" flow only if measurements show the synchronous path cannot meet the budget — keep it out of scope for the first phase.

**Files likely to change:** `backend/app/api/routes.py`, `backend/app/services/repository.py`, `backend/app/services/graph.py`, `backend/tests/test_api.py`, new perf regression test.

**Expected benefit.** The API stays responsive; NFR-2 becomes achievable; impact latency becomes roughly independent of graph size for the centrality term.

**Complexity:** M.

**Testing requirements.** Concurrent `/health` during an upload returns quickly (threadpool test with a deliberately slow scan); identical impact results before/after centrality memoization; risk score unchanged for existing fixtures; timing assertion with a generous margin (avoid flaky micro-benchmarks).

---

#### P0-3 — Persistence is metadata-only; after a restart the UI lists scans that cannot be opened

**Current problem.** SQLite keeps only summary rows. On restart, `_CACHE` is empty; `/api/repositories` still lists every previous upload, but `/graph`, `/files`, `/impact`, `/insights` return 404 ("Repository graph not in memory. Please re-upload."). There is no delete endpoint and no way to remove stale or failed scans. `reload_cache_from_db()` is a no-op. Combined with duplicate ids on re-upload, the history table only grows.

**Evidence.** `repository.py::_save_repository` (metadata columns only), `reload_cache_from_db` (`pass`), `routes.py::get_graph` 404 branch, no `@router.delete`.

**Proposed solution.** Persist the analysis artefact per scan: `files` JSON, `edges` JSON, cycle groups, risk inputs, scanner version. Hydrate `_CACHE` lazily on first access (`get_graph`/`compute_impact`), with a schema version so stale payloads are rejected cleanly. Add `DELETE /api/repositories/{id}` (cache + DB + artifacts) and a `scan_id`/`created_at`-ordered history. Keep `RepositoryInfo` and existing endpoints backward compatible.

**Files likely to change:** `backend/app/services/repository.py` (main), `backend/app/api/routes.py`, `backend/app/models/schemas.py`, `backend/tests/test_api.py`, new persistence tests; frontend `services/api.ts`, `store/appStore.ts`, `pages/OverviewPage.tsx`, `components/layout/TopNav.tsx`.

**Expected benefit.** Scans survive restarts; the existing history list becomes meaningful; users can clean up; no silent 404s.

**Complexity:** L.

**Testing requirements.** Simulate restart by clearing `_CACHE` and asserting graph/impact/insights still work; delete removes row + cache and subsequent GET is 404; duplicate upload creates two distinct, independently loadable scans; migration of an existing `patchpilot.db`; incompatible scanner version is detected.

---

### P1 — High priority

#### P1-1 — Upload is unbounded in memory and has no decompression budget

**Current problem.** `upload_repository` does `content = await file.read()` before any size check; the 100 MB archive limit is enforced afterwards inside `scan_zip_archive`, after the whole body is already in RAM. Inside the ZIP there is a 2 MB per-file limit and a 2,000 source-file limit, but no **total uncompressed** budget, so a valid-looking 100 MB archive can expand to gigabytes across non-source entries that are still decompressed one by one. Zip-bomb protection is therefore effectively absent.

**Evidence.** `routes.py::upload_repository`; `scanner.py::scan_zip_archive` (per-entry `file_size` check only, `raw_sources` keeps every source in memory).

**Proposed solution.** Reject early on `Content-Length` (> limit → 413); stream the upload to a temp file with a hard byte cap; enforce a total uncompressed budget while iterating `infolist()` (sum `file_size` before reading, plus a running counter on actual bytes read); abort with a clear 422/413 and a structured error. Free `raw_sources` as soon as each file is parsed where practical.

**Files likely to change:** `backend/app/api/routes.py`, `backend/app/services/scanner.py`, `backend/app/models/schemas.py` (error model), `backend/tests/test_api.py`, `backend/tests/test_scanner.py`.

**Expected benefit.** A hostile or accidental large upload cannot exhaust process memory; limits become enforceable and explainable.

**Complexity:** M.

**Testing requirements.** Oversized `Content-Length` → 413 without reading everything; crafted high-ratio archive → 422 with a clear message; per-entry and total budgets each have a test; normal uploads unchanged; empty/non-zip still 400.

---

#### P1-2 — Graph payload and rendering do not scale to the documented 500-file target

**Current problem.** `/graph` returns every node and edge with full metadata on every request; there is no server-side filter, pagination or projection. The client rebuilds the entire Cytoscape instance whenever `categoryFilter` or `graphLayout` changes (`GraphPage` effect deps `[graphData, categoryFilter, graphLayout]`), re-runs a force layout, then runs `separateOverlaps`, an O(N²) pairwise pass. The production bundle is a single 860 kB chunk.

**Evidence.** `GraphPage.tsx` build effect and `separateOverlaps`; `graph.py::get_graph_data`; Stage 2 build output recorded `dist/assets/index-*.js 860.01 kB`.

**Proposed solution.** (a) Keep one Cytoscape instance and toggle element visibility/classes for filters instead of rebuilding. (b) Replace the O(N²) overlap pass with Cytoscape's `nodeOverlap`/`cose` spacing, or apply it only below a node threshold. (c) Lazy-load Cytoscape/ELK and code-split pages so the initial route stays small. (d) Optionally add `?category=`/`?limit=` to `/graph` as an additive, backward-compatible projection for very large graphs.

**Files likely to change:** `frontend/src/pages/GraphPage.tsx`, `frontend/vite.config.ts` (manual chunks or dynamic imports), `frontend/src/App.tsx`, `backend/app/api/routes.py` + `repository.py` (only if server filtering is added).

**Expected benefit.** Meets NFR-2/NFR-3 for 500-file repositories; faster first paint; less CPU on filter changes.

**Complexity:** M.

**Testing requirements.** Layout completes within the target on a generated 500-node graph; filter changes do not re-run layout; `tsc --noEmit` and `npm run build`; bundle-size check.

---

#### P1-3 — Risk score is not reproducible as a single source of truth and is only partly explainable

**Current problem.** Thresholds are implemented twice: `graph.py::compute_risk_score` computes a `level_str` that the caller ignores, while `repository.py::compute_impact_analysis` re-derives `risk_level` from the numeric score and also declares an unused `risk_level_map`. The centrality signal compares against an approximate "top 10%" derived from a sorted list (index `len//10`), recomputed per request. `risk_explanation` is prose with no per-factor points, so two files with the same score can have very different causes and the user cannot see the weights.

**Evidence.** `graph.py` lines defining `score`, `level_str`, centrality block; `repository.py::compute_impact_analysis` (`risk_level_map`, second threshold ladder); `schemas.py::ImpactSummary` has no breakdown field.

**Proposed solution.** One function returns `(score, level, factors[])` where each factor has `key`, `label`, `raw_value`, `weight`, `points`, and `capped`. Store thresholds as module constants used by both layers. Add optional `risk_factors` to `ImpactSummary` (additive, default empty list keeps clients working). Compute centrality once per graph (see P0-2) and use a documented percentile rule.

**Files likely to change:** `backend/app/services/graph.py`, `backend/app/services/repository.py`, `backend/app/models/schemas.py`, `frontend/src/types/api.ts`, `frontend/src/pages/ImpactPage.tsx`, `backend/tests/test_graph.py`, `backend/tests/test_api.py`.

**Expected benefit.** Deterministic, auditable scoring; identical scores before/after refactor for existing fixtures; the UI can show why a file is risky.

**Complexity:** M.

**Testing requirements.** Boundary tests at 19/20, 44/45, 69/70; factor points sum to score; caps respected; cycle/test/centrality factors isolated; snapshot of existing fixture scores unchanged.

---

#### P1-4 — Repository management is incomplete (history listed but unusable, no delete, duplicates)

**Current problem.** `App.tsx` calls `listRepositories()` and stores the result, but nothing renders it. Once a user loads a second repository, the first is only reachable by uploading again. There is no delete, no rename, no rescan, and no distinction between scans of the same repository. Re-uploading the same ZIP creates a new id and a new row each time.

**Evidence.** `App.tsx` useEffect; no consumer of `repositories` in any page; `process_zip_upload` `uuid4()`; no DELETE route.

**Proposed solution.** Add a repository picker (overview + top nav) fed by the existing list; `DELETE /api/repositories/{id}`; on upload, detect an identical name+size fingerprint and offer "replace" instead of blind duplication; show scan timestamp and source type. Depends on P0-3 for loadable history.

**Files likely to change:** `frontend/src/pages/OverviewPage.tsx`, `components/layout/TopNav.tsx`, `store/appStore.ts`, `services/api.ts`, `backend/app/api/routes.py`, `repository.py`.

**Expected benefit.** The persistence work becomes visible; users can move between scans; stale data can be removed.

**Complexity:** M (frontend-heavy), depends on P0-3.

**Testing requirements.** API tests for delete and duplicate handling; manual UI check of picker/switch; store reset on repo change (avoid stale graph/impact state).

---

#### P1-5 — Verification gaps: no frontend tests, no persistence/perf tests, and permissive assertions

**Current problem.** 119 backend tests exist (Stage 2), but:
* Zero frontend tests — graph colour logic, risk badge mapping, store transitions and the import-click path are untested.
* No test clears `_CACHE` to simulate a restart, so P0-3 is invisible to the suite.
* No performance guard, so P0-1/P0-2 can regress silently.
* Some assertions can pass without exercising the behaviour: `test_demo_load` accepts `500`; `test_zip_path_traversal_rejected` only asserts inside `if response.status_code == 201`; `test_upload_valid_zip` returns an id instead of asserting a fixture; `test_import_in_comment_ignored` only checks that the real import is present, not that the commented one is absent.

**Evidence.** `backend/tests/test_api.py` as read; no test files under `frontend/src`.

**Proposed solution.** Add targeted tests where risk is highest rather than a broad suite: restart/persistence, cycle budget, upload limits, risk boundaries, scanner false-positive cases. Add a minimal Vitest setup for pure frontend utilities (`graphUtils`, store reducers). Tighten the permissive assertions to real expectations (and fix the traversal test to require 201 with a filtered path, or accept 400 explicitly).

**Files likely to change:** `backend/tests/*`, new `backend/tests/test_persistence.py`, `backend/tests/test_performance.py`; `frontend/package.json`, new `frontend/src/**/*.test.ts`, `frontend/vitest.config.ts`.

**Expected benefit.** The P0 fixes get regression protection; future refactors are safe; tests stop passing vacuously.

**Complexity:** M.

**Testing requirements.** Each new test must fail against the pre-fix code where practical (characterization first); CI runs backend + frontend type-check + frontend tests.

---

#### P1-6 — Unresolved and external imports are discarded, so the graph silently under-reports

**Current problem.** `scanner.py` keeps only imports that resolve to a scanned file. External packages and unresolvable local paths disappear entirely. Consequences: (a) fan-out/fan-in and impact metrics understate coupling; (b) users cannot distinguish "no imports" from "imports we could not resolve"; (c) `DependencyEdge.kind` has a `package` value and `ArchitectureInsight.type` has an `unresolved` value, but neither is ever produced; (d) the README claims external packages appear as external nodes, which is not true.

**Evidence.** `scanner.py` resolution loops (`if resolved: resolved_imports.append(resolved)`); `schemas.py` enum values; `graph.py` insight section 5 is a comment only.

**Proposed solution.** Preserve raw import specifiers alongside resolved ones (e.g. `raw_imports`/`unresolved_imports` on `FileInfo`, additive). Emit an `unresolved` insight with counts per file, capped. Optionally emit external package nodes in a **separate** list so the main graph stays file-to-file and impact semantics are unchanged. Update the README claim either way.

**Files likely to change:** `backend/app/services/scanner.py`, `graph.py`, `repository.py`, `models/schemas.py`, `frontend/src/types/api.ts`, `pages/InsightsPage.tsx`, `docs/README`.

**Expected benefit.** Honest graph completeness; a new actionable insight; metrics that reflect real coupling.

**Complexity:** M.

**Testing requirements.** External package not counted as an edge but visible as unresolved; unresolvable relative path reported; no change to existing impact counts on fixtures; capped insight output.

---

### P2 — Medium priority

#### P2-1 — TypeScript extraction is regex-based and matches inside comments and strings
`TS_IMPORT_RE`/dynamic/require regexes scan raw text. `test_import_in_comment_ignored` only asserts the real import is found; a commented import still becomes an edge if the target file exists, inflating fan-out and impact. **Solution:** strip line/block comments and string/template literals with a small state machine before regex matching (no new dependency), or accept the limitation and mark it in the UI. **Files:** `scanner.py`, `test_scanner.py`. **Benefit:** fewer false edges. **Complexity:** S–M. **Tests:** commented import ignored, string containing import ignored, regex-inside-template-literal, real imports unchanged.

#### P2-2 — Python `from . import sibling` resolves to the package `__init__`, and src-layout is unsupported
`extract_py_imports` emits bare dots for `from . import x`, which `resolve_import` maps to the current directory's `__init__.py` (a false/self edge) instead of the sibling module(s). `sys.path`/`src/` layouts and absolute imports rooted at `src/` are not inferred, so valid edges are missed for non-repo-root packages. **Solution:** use the `ImportFrom.names` list to resolve each alias (`from . import x` → `./x.py` or `./x/__init__.py`), and document the repo-root-relative assumption rather than guessing `sys.path`. **Files:** `scanner.py`, `test_scanner.py`, `test_integration.py`. **Complexity:** S. **Tests:** `from . import x`, `from . import x as y`, `from ..pkg import z`, src-layout documented as unsupported.

#### P2-3 — Category heuristics produce demonstrable false positives
`TEST_PATTERNS` contains `test_` and `spec_` as bare substrings, so `latest_version.ts` (contains `test_`) is classified as a test file and excluded from impact results. `ENTRY_FILES` matches by basename only, so `src/services/index.ts` is `Entry`. Directory names containing `component`, `service`, `data`, etc. override the file's own role because `combined = name + " " + path` is matched with `search`. **Solution:** anchor test detection to path segments/basename patterns (`(^|/)(test_|tests?/)|(_test|\.test|\.spec)\.`), check entry files only at repo root or `src` root, and prefer basename over full-path matches. **Files:** `scanner.py`, `test_scanner.py`. **Benefit:** correct impact counts and test recommendations. **Complexity:** S. **Tests:** negative cases for each pattern; existing positive cases still pass.

#### P2-4 — tsconfig handling is narrower than real projects
Only the shallowest `tsconfig.json` is read; `extends` is not followed; `baseUrl` is normalized with `base_prefix = base_url.strip("./")`, which turns `"../src"` into `"src"`; only the first `paths` target is used; JSONC (comments/trailing commas) is rejected. **Solution:** use the documented limitation, or implement `extends` + JSONC stripping with a clear cap. **Files:** `scanner.py`, `test_scanner.py`. **Complexity:** M. **Tests:** `baseUrl: "."`, `"./src"`, `"../src"`, `extends`, multi-target, JSONC comment tolerance.

#### P2-5 — Impact detail cost is per-file and test mapping is only one hop
`make_impacted` calls `find_path_to_changed` (a shortest-path BFS) for **every** affected file, on top of the reverse BFS that already computed depths. Test recommendations only find tests that import the changed file or a directly affected file; tests covering transitively affected modules are missed, and FR-6's "commands for manual test execution" is absent. **Solution:** reuse the parent map from the single reverse BFS to reconstruct a shortest path (or store the predecessor), and derive test coverage transitively with priority tiers; add a suggested command (`pytest <path>` / `npm test -- <path>`) per recommendation. **Files:** `graph.py`, `repository.py`, `schemas.py`, `test_graph.py`, `test_api.py`, `ImpactPage.tsx`. **Complexity:** M. **Tests:** path correctness equals current output on fixtures; transitive test found; command format.

#### P2-6 — API consistency and coupling
Three endpoints have no `response_model` (`/tests/recommendations`, `/report`, partially `/insights`), so contract drift is invisible to OpenAPI. Routes read `repo_svc._CACHE` directly and implement demo-reload logic inline three times. Errors are inconsistent (`404`, `503`, `500` with plain strings; `ErrorResponse` is declared but never used). No request id or structured logging. **Solution:** add response models, move cache/demo logic behind `repository` functions (`ensure_loaded(repo_id)`), standardize error bodies, add a request-id middleware. **Files:** `routes.py`, `repository.py`, `schemas.py`, `main.py`. **Complexity:** S–M. **Tests:** OpenAPI schema snapshot; 404/422/503 bodies; no private access (lint by grep in review).

#### P2-7 — Frontend dead code, misleading inspector, no error boundary
`components/graph/CytoscapeGraph.tsx` (435 lines) and `useCytoscapeControls` are unused; `getImpactNodeColor`, `CATEGORY_SHAPES`, `recharts` and `cytoscape-elk` are effectively dead (ELK only referenced by the dead file). `FileInspector` shows `imports.length` labelled "Incoming" and `exports.length` labelled "Outgoing", but the API's incoming/outgoing counts mean dependents/imports. Clicking an import in the inspector updates `selectedFileId` without fetching that file's info, so the panel keeps showing the previous file. There is no error boundary, and one global `searchQuery` is shared between the explorer, top nav and overview. **Solution:** delete the dead component (or adopt it and delete the duplicate path), fix the labels to imports/dependents using `GraphNode.incoming_count`, fetch on import click (or route through the existing `setSelectedFileInfo` path), add an error boundary, scope search state per view. **Files:** `FileInspector.tsx`, `GraphPage.tsx`, `App.tsx`, `appStore.ts`, `graphUtils.ts`, `CytoscapeGraph.tsx`. **Complexity:** S–M. **Tests:** tsc/build + a store test for selection; visual check of labels.

#### P2-8 — HTML report interpolates scanned data without escaping
`ReportPage.generateHtmlReport` builds HTML by template string with `${repo?.name}`, file paths, insight titles/descriptions and recommendations. A crafted filename or path in an uploaded ZIP becomes markup/script in the downloaded report. **Solution:** escape all interpolated text (`&<>"'`) or build the report server-side with an escaping serializer. **Files:** `ReportPage.tsx` (or `routes.py` if moved server-side). **Complexity:** S. **Tests:** a unit test with a `<script>` filename asserting escaped output.

#### P2-9 — `.env` is ignored and the DB path depends on the CWD
`python-dotenv` is installed but never invoked; the documented `uvicorn app.main:app` command does not pass `--env-file`. `PATCHPILOT_DB` default is CWD-relative. Result: `CORS_ORIGINS`, DB location and optional API key from `.env` silently do nothing, and starting from the repo root creates a second empty database. **Solution:** load `.env` explicitly at startup (or document `--env-file ../.env`), resolve the default DB relative to `backend/` (`Path(__file__).parent.parent / "patchpilot.db"`). **Files:** `main.py`, `repository.py`, `.env.example`, `README.md`. **Complexity:** S. **Tests:** env override respected; default path stable regardless of CWD.

#### P2-10 — Category node shapes required by FR-3 are not applied
`GraphPage`'s stylesheet hardcodes `shape: 'round-rectangle'` while `CATEGORY_SHAPES` exists unused. Either apply per-category shapes via a data mapping or amend FR-3. **Files:** `GraphPage.tsx`, `graphUtils.ts`. **Complexity:** S. **Tests:** visual check; no runtime test needed.

---

### P3 — Optional / future

| Item | Note |
|------|------|
| Additional languages (Go, Java, Rust) | Requires per-language parsers; the scanner abstraction is currently Python/TS-specific. |
| Git diff / PR integration | The demo UI already says "PR #142" but nothing reads git. High user value, medium cost. |
| Incremental / watch-mode scans | Needs persistent artefacts (P0-3) first. |
| GraphML/DOT export | Cheap once the graph payload is stable. |
| AI summaries (Gemini) | README and `.env.example` advertise it; **no implementation exists**. Either build it behind a key check or remove the claim. |
| Auth / multi-user / cloud mode | Out of scope for a local single-user tool. |
| Observability (metrics, structured logs, tracing) | A request-id middleware is a cheap first step (P2-6). |
| CI pipeline | No workflow files exist. |
| Docs drift | README says "60 tests" (actual 119), claims external package nodes (absent) and AI summaries (absent). |
| Dependency hygiene | `recharts`, `aiofiles`, `cytoscape-elk` unused; `npm run lint` references ESLint which is not a devDependency and not installed. |
| API versioning (`/api/v1`) | Breaking-change safety once external clients exist. |

---

## 6. What is already solid (do not rewrite)

* Graph semantics are consistent and documented: A→B = "A imports B"; impact traverses the reverse graph.
* `compute_impact` is a single reverse BFS with shortest-path depths; Stage 2 verified depth accuracy, multiple paths, cycles and determinism.
* Resolution strategy is principled: relative-first, alias second, absolute Python third, and **never** basename guessing; ambiguity intentionally unresolved.
* Scanner is pure and read-only; no uploaded code is executed; exclusions, per-file size and source-file count limits exist.
* Security basics are in place: path traversal rejection, CORS allow-list, no secrets in source.
* Frontend type safety is real (`strict: true`, `tsc --noEmit` green in Stage 2) and the UI has consistent empty/loading/error states.
* Test suite is substantive for the analysis core (119 tests) with an integration fixture covering duplicates, aliases, cycles and absolute Python imports.

---

## 7. Audit limitations

* No browser or dev-server run in this turn; UI findings come from source reading, not from exercising the rendered app.
* Performance figures use synthetic graphs. They establish complexity and worst-case behaviour, not the latency of any specific real repository.
* The Stage 2 test baseline (119 passed) is taken from the verified Stage 2 report; the suite was not re-run during this planning audit.
* No external load, security scanning or dependency-vulnerability tooling was used.
