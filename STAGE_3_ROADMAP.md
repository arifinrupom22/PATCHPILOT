# STAGE 3 — ROADMAP

**Project:** PATCHPILOT
**Basis:** `STAGE_3_AUDIT_REPORT.md` (findings P0-1 … P3)
**Rule:** Planning only. No phase below has been started. Each phase is independently shippable, keeps existing endpoints working, and ships with automated tests.

---

## 1. Guiding principles

1. **Correctness and bounded cost before features.** A tool that hangs on upload (P0-1), blocks its own API (P0-2) or loses scans on restart (P0-3) cannot be trusted with any new capability.
2. **Preserve the analysis contract.** Edge direction, reverse-BFS impact, resolution order (relative → alias → absolute Python, never basename) and existing response fields stay as they are. New data is additive and optional.
3. **No unnecessary dependencies.** Every phase below is achievable with the current stack (FastAPI, Pydantic v2, NetworkX, React, Zustand, Cytoscape). A dev-only test runner is the single proposed addition.
4. **Small phases, measurable exits.** Each phase has a completion criterion that can be checked by a command, not by opinion.
5. **Tests fail first.** For every P0/P1 defect, add a characterization test that reproduces the current behaviour (or the defect) before changing code where practical.

Complexity scale: **S** ≤ 1 day, **M** 2–4 days, **L** 1–2 weeks (single developer, including tests).

---

## 2. Recommended implementation order

```
Phase 3.1  Cycle detection & scan-time safety        (P0-1)        M
Phase 3.2  Non-blocking execution & upload limits    (P0-2, P1-1)  M
Phase 3.3  Durable persistence & repo management     (P0-3, P1-4)  L
Phase 3.4  Risk score v2 with breakdown              (P1-3)        M
Phase 3.5  Analysis completeness & reporting         (P1-6, P1-2)  M
Phase 3.6  Graph scalability & frontend cleanup      (P1-2, P2-7)  M
Phase 3.7  Import-extraction accuracy                (P2-1…4)      M
Phase 3.8  Test, CI & contract hardening             (P1-5, P2-6)  M
```

Why this order:

* 3.1 removes the only defect that can make the application **unusable on a normal repository**; it is also the smallest self-contained change.
* 3.2 makes every later phase's latency measurable and prevents the API from stalling while 3.3 writes larger artefacts.
* 3.3 must precede 3.6's large-graph work and 3.5's unresolved-import surface, because both want a stable persisted payload.
* 3.4 changes the meaning of nothing else, but everything downstream displays risk; fix it before UI polish.
* 3.5 and 3.6 are user-visible improvements that depend on the core being trustworthy.
* 3.7 is accuracy work with a contained blast radius; doing it earlier risks invalidating fixture expectations mid-refactor.
* 3.8 formalises guards that 3.1–3.7 introduce incrementally. A CI workflow can be added at the start of 3.1 without waiting.

Dependency notes:

* 3.3 depends on 3.1 (cycle artefacts must be bounded before being persisted).
* 3.4 depends on 3.2 (centrality memoization lives in the scan cache introduced there).
* 3.6's server-side projection is optional and can ship after 3.3; the client-side parts are independent.
* 3.8 is continuous; the phase number marks the point where the harness is consolidated.

---

## 3. Phases

### Phase 3.1 — Cycle detection and scan-time safety

**Objective.** Make circular-dependency detection linear-time in the common case and hard-bounded in the worst case, so no upload can hang the process.

**Scope.**
* Replace eager `list(nx.simple_cycles(G))` with `nx.strongly_connected_components`, self-loop detection and capped representative-cycle enumeration (max cycles, max cycle length, time budget).
* Store a structured cycle result: `groups[]` (members, size, severity), `total_cycles`, `truncated`, `backend_version`.
* Define `circular_dependency_count` as the number of cyclic SCCs; document the semantic change. Keep the field name and type.
* Keep deterministic ordering (sorted members, sorted groups).

**Out of scope.** Cycle visualisation, new endpoints, UI changes.

**Files.** `backend/app/services/graph.py`, `repository.py`, `models/schemas.py`, `backend/tests/test_graph.py`, `test_integration.py`, `test_api.py`.

**API compatibility.** `RepositoryInfo.circular_dependency_count` remains an `int`; its value changes meaning from "number of simple cycles" to "number of cyclic components". Any additive `cycle_groups` field is optional. Existing consumers keep working.

**Tests.**
* Self-loop, 2-node, 3-node, two independent SCCs, overlapping cycles, acyclic graph.
* Dense synthetic graph (60 nodes, ring + cross edges) completes under a fixed budget.
* Truncation flag set when the cap is hit; count remains correct.
* Existing fixtures still report a cycle.

**Completion criteria.**
* No `nx.simple_cycles` call outside the capped helper.
* The 60-node synthetic case that currently takes 24.8 s finishes in < 1 s and allocates a bounded result.
* Full backend suite green; determinism test stable across runs.

**Complexity.** M.

---

### Phase 3.2 — Non-blocking execution and upload limits

**Objective.** Keep the API responsive while scanning/analysing, and make upload size limits actually enforceable.

**Scope.**
* Wrap scan, graph build and impact computation in `run_in_threadpool` with a per-repository lock.
* Precompute betweenness centrality once per graph and cache it; pass into risk scoring.
* Stream the upload with a hard byte cap; reject early on `Content-Length`; enforce a total uncompressed budget while reading ZIP entries.
* Return 413/422 with a structured error body; keep 400 for non-ZIP/empty.

**Out of scope.** Async job queue, progress websockets, background workers.

**Files.** `routes.py`, `services/scanner.py`, `services/repository.py`, `services/graph.py`, `models/schemas.py`, `tests/test_api.py`, `tests/test_scanner.py`, new perf test.

**API compatibility.** Same paths and success payloads. New error statuses (413) are additive; current clients surface `detail`.

**Tests.**
* `/health` answers while a deliberately slow scan runs.
* Oversized archive rejected before full read; high-ratio archive rejected by the budget.
* Impact results identical before/after centrality memoization on all fixtures.
* 1,000-node synthetic repository impact under the NFR-2 budget (generous margin, marked slow).

**Completion criteria.**
* No CPU-bound call runs directly on the event loop in `routes.py`.
* Measured impact latency for 1,000 nodes drops from ~2.4 s to < 1 s.
* Upload of a 200 MB body returns 413 and does not allocate 200 MB.
* Full backend suite green.

**Complexity.** M.

---

### Phase 3.3 — Durable persistence and repository management

**Objective.** Scans survive a restart, the existing history list becomes usable, and users can delete scans.

**Scope.**
* New tables (or JSON columns) for scan artefacts: files, edges, cycle groups, scanner version, created_at. Migration from the existing `repositories` table.
* Lazy hydration of `_CACHE` from the DB on first access (`ensure_loaded`), with version validation and a clean 409/422 if the artefact is stale.
* Implement `reload_cache_from_db` semantics; remove the `pass`.
* `DELETE /api/repositories/{id}` (cache + row + artefacts).
* Upload fingerprinting (name + bytes + size) to offer replace/no-op instead of silent duplicates.
* UI: repository picker on Overview and TopNav; switching clears graph/impact/insight state; delete with confirmation.

**Out of scope.** Multi-user ownership, cloud storage, historical diff between scans.

**Files.** `services/repository.py` (major), `api/routes.py`, `models/schemas.py`, `tests/test_api.py`, new `tests/test_persistence.py`; `frontend/src/services/api.ts`, `store/appStore.ts`, `pages/OverviewPage.tsx`, `components/layout/TopNav.tsx`.

**API compatibility.** `RepositoryListItem` gains optional fields only; existing GET payloads unchanged. `DELETE` is new.

**Tests.**
* Restart simulation: scan, clear `_CACHE`, then graph/files/impact/insights all succeed.
* Delete removes row and cache; subsequent GET is 404.
* Two uploads of the same archive are independently loadable and deletable.
* Migration test against a database created by the current schema.
* Store resets on repository switch (frontend unit test).

**Completion criteria.**
* Restarting the backend does not require a re-upload to view a previous scan.
* `/api/repositories` never lists an id that 404s on `/graph`.
* Deleting the last scan leaves a clean empty state in the UI.

**Complexity.** L.

---

### Phase 3.4 — Risk score v2 with an explainable breakdown

**Objective.** One implementation of the scoring rules, with per-factor points exposed to the API and the UI.

**Scope.**
* `compute_risk_score` returns `score`, `level` and `factors[]` (`key`, `label`, `raw`, `weight`, `points`, `capped`).
* Shared threshold constants; delete the duplicate ladder and unused `risk_level_map` in `repository.py`.
* Centrality from the cache (3.2), with a documented percentile rule.
* Optional additive `risk_factors` on `ImpactSummary`; render a compact factor table/expandable list in `ImpactPage`.
* Fix the "has test coverage" check to use actual test predecessors rather than substring matching on node ids.

**Out of scope.** ML-based scoring, per-language weights, configurable thresholds.

**Files.** `services/graph.py`, `services/repository.py`, `models/schemas.py`, `tests/test_graph.py`, `tests/test_api.py`; `frontend/src/types/api.ts`, `pages/ImpactPage.tsx`.

**API compatibility.** `risk_score`, `risk_level`, `risk_explanation` keep their types and meaning; `risk_factors` is optional.

**Tests.**
* Boundary values (19/20, 44/45, 69/70) for level mapping.
* Factor points sum to the reported score (within rounding).
* Each cap exercised (direct 20, indirect 10, fan-in 10, cycle 15, tests 8, centrality 10).
* Existing fixture scores unchanged or the change is explained in the phase report.

**Completion criteria.**
* Exactly one threshold definition exists in the backend.
* Every score displayed in the UI can be decomposed into visible factors.
* NFR-2 timing holds with the breakdown enabled.

**Complexity.** M.

---

### Phase 3.5 — Analysis completeness and reporting

**Objective.** Stop silently discarding unresolvable dependencies, and make cycle/impact reporting honest and navigable.

**Scope.**
* Preserve unresolved/external import specifiers (additive fields), emit an `unresolved` architecture insight (capped, grouped by file).
* Group cycle insights by SCC (from 3.1), show size and members, keep the existing top-10 display cap as a UI concern rather than a data cap.
* Reconstruct dependency paths from the reverse-BFS predecessor map instead of one shortest-path search per impacted file.
* Transitive test mapping with priority tiers; add a suggested run command per recommendation (FR-6).
* Update the README claims that do not match reality (external package nodes, test count).

**Out of scope.** New languages, git integration.

**Files.** `services/scanner.py`, `graph.py`, `repository.py`, `models/schemas.py`, `tests/*`; `frontend/src/types/api.ts`, `pages/InsightsPage.tsx`, `pages/ImpactPage.tsx`, `README.md`.

**API compatibility.** New optional fields on `FileInfo`, `GraphData` and `TestRecommendation`; no removals.

**Tests.**
* External import visible as unresolved, not as an edge.
* Unresolvable relative import reported.
* Dependency path identical to current output on fixtures; no extra BFS calls (measured).
* Test recommendation for a transitively affected module; command string format.
* Insight cap/truncation behaviour.

**Completion criteria.**
* Graph completeness is representable in the API and shown in Insights.
* No silent drop of a non-empty import list.
* Impact detail latency no longer scales with `affected × E`.

**Complexity.** M.

---

### Phase 3.6 — Graph scalability and frontend cleanup

**Objective.** Keep the graph usable at the documented 500-file target and remove the duplicate/dead rendering path.

**Scope.**
* Single Cytoscape instance; filters toggle visibility/classes instead of rebuilding; layout not re-run on filter change.
* Remove or adopt `CytoscapeGraph.tsx`; delete `useCytoscapeControls` and unused helpers.
* Lazy-load Cytoscape and code-split routes; target main chunk < 500 kB.
* Threshold the O(N²) overlap pass or delegate spacing to the layout.
* Fix inspector labels (imports/dependents) and import-click navigation; add an error boundary; scope search per view.
* Apply per-category node shapes or amend FR-3.

**Out of scope.** New graph algorithms, WebGL renderer, server-side graph filtering (optional add-on).

**Files.** `pages/GraphPage.tsx`, `components/graph/*`, `components/inspector/FileInspector.tsx`, `App.tsx`, `store/appStore.ts`, `utils/graphUtils.ts`, `vite.config.ts`, `components/layout/TopNav.tsx`.

**API compatibility.** No backend change unless the optional projection query is added.

**Tests.** Store tests for filter/selection; `tsc --noEmit`; `npm run build` with a bundle-size assertion; manual visual check at 500 nodes (documented, not automated).

**Completion criteria.**
* Filter switch does not trigger a new layout or instance rebuild.
* Main JS chunk < 500 kB; graph page lazy-loaded.
* No unused graph component remains; `tsc` and build green.
* Inspector shows the selected file's imports/dependents correctly.

**Complexity.** M.

---

### Phase 3.7 — Import-extraction accuracy

**Objective.** Reduce false edges and false categories without replacing the resolution strategy.

**Scope.**
* Strip comments and string/template literals before TS regex extraction.
* Resolve `from . import name` via `ImportFrom.names`; document src-layout limitation.
* Anchor test/entry/category patterns to path segments and basenames; add negative cases.
* tsconfig: correct `baseUrl` normalization (no `strip("./")`), support `extends`, tolerate JSONC, try multiple `paths` targets in order.
* Load `.env` explicitly (or document `--env-file`) and make the default DB path independent of CWD.

**Out of scope.** Full TypeScript compiler/LSP, new language parsers.

**Files.** `services/scanner.py`, `main.py`, `services/repository.py`, `tests/test_scanner.py`, `tests/test_integration.py`, `.env.example`, `README.md`.

**API compatibility.** Extraction changes can alter edge counts for existing projects. That is the point; record a before/after table on the integration fixture and demo repo in the phase report.

**Tests.**
* Commented/stringified imports ignored; real imports unchanged.
* `from . import x` resolves to the sibling; package `__init__` still resolves.
* Negative category cases (`latest_version.ts`, `src/services/index.ts`).
* tsconfig `baseUrl` variants and `extends`.
* Env override and stable DB path.

**Completion criteria.**
* A documented 12-case extraction table passes.
* Demo repository graph remains cycle-free/expected and the integration fixture expectations are updated deliberately (not loosened).
* Full backend suite green.

**Complexity.** M.

---

### Phase 3.8 — Test, CI and contract hardening

**Objective.** Make the improvements above regression-proof and stop vacuous assertions.

**Scope.**
* Add Vitest + React Testing Library for pure frontend logic (graphUtils, store transitions, report escaping).
* Tighten permissive tests: `test_demo_load` must not accept 500 silently; traversal test must assert an explicit status; `test_upload_valid_zip` should assert instead of returning.
* Add contract tests for every endpoint's `response_model`; add `response_model` to the three endpoints missing it.
* Add a request-id middleware and standard error body; move `_CACHE` access behind repository functions.
* Add a CI workflow (backend pytest, frontend type-check, frontend tests, build) and a slow-test marker for perf budgets.
* Dependency hygiene: remove unused packages or use them; add ESLint as a devDependency or delete the lint script.

**Out of scope.** Coverage-percentage gate on legacy code, mutation testing.

**Files.** `backend/tests/*`, `api/routes.py`, `services/repository.py`, `main.py`, `models/schemas.py`; `frontend/package.json`, `frontend/vitest.config.ts`, `frontend/src/**/*.test.ts(x)`, `.github/workflows/ci.yml`, `README.md`.

**API compatibility.** Error bodies change shape to the declared `ErrorResponse`; documented in the phase report. Success payloads unchanged.

**Tests.** The suite itself; CI green on a clean checkout.

**Completion criteria.**
* CI runs backend + frontend type-check + frontend tests + build on every push.
* No test passes only because a branch was skipped.
* OpenAPI shows a response model for every endpoint.
* `npm run lint` either works or no longer exists.

**Complexity.** M.

---

## 4. P3 backlog (not scheduled)

| Item | Trigger to schedule |
|------|---------------------|
| Git diff / PR-aware impact | After 3.3 provides persisted scans. |
| Incremental rescan | After 3.3 + 3.2 budgets. |
| GraphML/DOT export | After 3.5 stabilises the payload. |
| Additional languages | Only with a real user request; requires a parser abstraction. |
| AI summaries | Only if the advertised feature is wanted; otherwise delete the claim. |
| Auth / cloud mode | Out of scope for a local tool. |
| Observability (metrics/tracing) | After 3.8's request ids. |
| `/api/v1` versioning | Before any external client is supported. |

---

## 5. Cross-phase risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| `circular_dependency_count` semantics change (3.1) | Dashboard number changes for existing scans | Keep the field, document the definition, show `total_cycles` separately. |
| Persisted payload schema evolves (3.3, 3.5) | Old artefacts unreadable | Store `scanner_version` + `payload_version`; reject with a clear "rescan required" instead of crashing. |
| Threadpool + shared NetworkX graph (3.2) | Concurrent mutation / inconsistent reads | Graph is built once and treated as read-only; guard cache writes with a per-repo lock. |
| SQLite write contention (3.3) | `database is locked` under concurrent uploads | WAL mode, `busy_timeout`, short transactions, one connection per operation. |
| Scoring changes invalidate fixtures (3.4) | Noisy test churn | Compute before/after on all fixtures; only accept changes that are explained. |
| Extraction changes shift edge counts (3.7) | Impact numbers move | Deliberate before/after table in the phase report; no loosening of assertions. |
| Timing assertions are flaky | CI noise | Generous budgets, `slow` marker, or assert complexity proxies (call counts) instead of wall time where possible. |
| UI polish without backend truth (3.6) | Pretty but wrong | Land 3.3–3.5 first; UI reads only persisted, verified data. |

---

## 6. Definition of done for Stage 3

Stage 3 is complete when, on a clean checkout:

1. A repository with a cyclic import graph scans without hanging, and the upload is rejected cleanly if it exceeds a byte or file budget.
2. The API answers health checks while a scan is running, and impact analysis on a 1,000-node repository completes under one second.
3. A scan survives a backend restart and can be reopened and deleted from the UI.
4. Every displayed risk score decomposes into visible, documented factors.
5. Unresolvable imports are reported rather than silently dropped.
6. The graph page stays usable at 500 nodes and the initial bundle is under 500 kB.
7. CI runs backend tests, frontend type-check, frontend tests and the production build, and no test passes vacuously.
