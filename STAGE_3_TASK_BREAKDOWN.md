# STAGE 3 — TASK BREAKDOWN

**Project:** PATCHPILOT
**Companion documents:** `STAGE_3_AUDIT_REPORT.md`, `STAGE_3_ROADMAP.md`
**Status:** Planning only — nothing below has been implemented.
**Estimate basis:** one developer familiar with the codebase, including tests and review. **S** ≤ 2 h, **M** 2–6 h, **L** 1–2 days, **XL** 3–5 days.

---

## 0. Working agreement for every task

* No source change lands without at least one automated test that would fail before it.
* No existing endpoint is removed; new response fields are optional with defaults.
* No existing test assertion is loosened. If expected output legitimately changes (cycle count semantics, extraction accuracy), the task must include a before/after table in its report.
* No new runtime dependency. Dev-only additions (Vitest, ESLint) must be justified in the task.
* Verification for every backend task: `cd backend && python -m pytest tests/ -q`.
  Verification for every frontend task: `cd frontend && npx tsc --noEmit -p tsconfig.json && npm run build`.
* Each task is a reviewable unit; tasks within a phase may be batched into one commit only if they are inseparable (schema + migration).

---

## 1. Phase 3.1 — Cycle detection and scan-time safety

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-1.1** | Characterization: pin current cycle output for self-loop, 2-node, 3-node, multi-cycle and acyclic graphs; add a failing budget test for a dense 60-node graph | `backend/tests/test_graph.py` | 6 new tests, 1 marked `slow` | M | — |
| **S3-1.2** | Add `find_cycle_groups(G, max_cycles, max_cycle_nodes)` using SCC condensation + capped enumeration; keep `find_circular_dependencies` as a thin wrapper for compatibility | `backend/app/services/graph.py` | unit tests for caps, truncation, determinism, self-loops | L | S3-1.1 |
| **S3-1.3** | Extend cycle result with `groups[]`, `total_cycles`, `truncated`; store in cache; define `circular_dependency_count` = cyclic SCC count | `services/repository.py`, `models/schemas.py` | `test_api.py` asserts count + additive fields | M | S3-1.2 |
| **S3-1.4** | Route cycle insights through groups (title/description from SCC members, deterministic order); keep 10-group display cap | `services/graph.py`, `tests/test_graph.py` | insight shape/order tests | M | S3-1.3 |
| **S3-1.5** | Perf guard: dense 60-node budget test asserts completion under a generous wall-clock bound and bounded result size | `backend/tests/test_performance.py` | new | S | S3-1.2 |

**Phase exit:** dense 60-node scan finishes well under 1 s; no eager `list(simple_cycles)` remains; full suite green.

---

## 2. Phase 3.2 — Non-blocking execution and upload limits

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-2.1** | Wrap `process_zip_upload`, `compute_impact_analysis`, `get_insights` in `run_in_threadpool`; add a per-repo `threading.Lock` around cache writes | `api/routes.py`, `services/repository.py` | concurrency test: `/health` responds while slow scan runs | M | — |
| **S3-2.2** | Compute betweenness centrality once per graph at scan time; store on cache; pass value into `compute_risk_score` (optional parameter, default preserves current behaviour) | `services/graph.py`, `repository.py` | identical scores on fixtures; call-count assertion via monkeypatch | M | S3-2.1 |
| **S3-2.3** | Stream upload to a temp file with hard byte cap; reject early using `Content-Length`; 413 response | `api/routes.py`, `schemas.py` | oversized content-length, chunked oversized body | M | — |
| **S3-2.4** | Enforce total uncompressed budget and per-entry budget while reading ZIP entries; structured `ValueError` messages | `services/scanner.py`, `tests/test_scanner.py` | zip-bomb ratio, total-budget breach, normal archive | M | S3-2.3 |
| **S3-2.5** | Map scan failures to 413/422 with `ErrorResponse`; keep 400 for non-ZIP/empty; log once with a request id placeholder | `routes.py`, `main.py` | status/body tests | S | S3-2.4 |
| **S3-2.6** | NFR-2 guard: 1,000-node synthetic impact under 1 s with generous margin, marked `slow` | `tests/test_performance.py` | new | S | S3-2.2 |

**Phase exit:** health stays responsive during a scan; 1,000-node impact < 1 s; hostile archives rejected without large allocations.

---

## 3. Phase 3.3 — Durable persistence and repository management

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-3.1** | Schema v2: `scan_artifacts(repo_id, payload_version, scanner_version, files_json, edges_json, cycles_json, created_at)`; `PRAGMA journal_mode=WAL`, `busy_timeout`; in-place migration from the v1 table | `services/repository.py` | migration test on a v1 database | L | S3-1.3 |
| **S3-3.2** | Serialize/deserialize `FileInfo` map, `GraphData` edges (not the NetworkX object) and cycle groups; rebuild `nx.DiGraph` on load | `services/repository.py` | round-trip equality test | L | S3-3.1 |
| **S3-3.3** | `ensure_loaded(repo_id)` lazy hydration with version validation; replace inline demo-reload logic in routes | `repository.py`, `routes.py` | load-after-`_CACHE.clear()` for graph/files/impact/insights | L | S3-3.2 |
| **S3-3.4** | `DELETE /api/repositories/{id}`: delete row + artefacts + cache; 404 when absent; idempotent semantics documented | `routes.py`, `repository.py`, `tests/test_api.py` | delete → 404; delete missing → 404 | M | S3-3.3 |
| **S3-3.5** | Upload fingerprint (name + size + sha256 of bytes) with "duplicate detected" response option; no silent duplicate rows | `repository.py`, `schemas.py` | duplicate upload test | M | S3-3.1 |
| **S3-3.6** | Frontend API client: `deleteRepository`; store actions for repo switch/reset; clear graph/impact/insights on change | `services/api.ts`, `store/appStore.ts` | store unit test (after S3-8.1) | M | S3-3.4 |
| **S3-3.7** | Repository picker UI on Overview (and TopNav), with scan timestamp, source type, delete confirmation | `pages/OverviewPage.tsx`, `components/layout/TopNav.tsx` | manual check; `tsc`/build | L | S3-3.6 |
| **S3-3.8** | Persistence test module: restart, delete, duplicate, migration, stale version | `backend/tests/test_persistence.py` | new module | M | S3-3.3 |

**Phase exit:** restart does not invalidate scans; no listed repository 404s; delete works end to end.

---

## 4. Phase 3.4 — Risk score v2

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-4.1** | Internal `RiskAssessment` (score, level, factors, explanation); `compute_risk_score` delegates and keeps its tuple signature | `services/graph.py` | factor decomposition tests | M | S3-2.2 |
| **S3-4.2** | Single threshold constants + level helper; delete the duplicate ladder and unused `risk_level_map` in `repository.py` | `graph.py`, `repository.py` | boundary tests at 19/20, 44/45, 69/70 | S | S3-4.1 |
| **S3-4.3** | Fix test-coverage factor to use real test predecessors; expose optional `risk_factors` on `ImpactSummary` | `graph.py`, `repository.py`, `models/schemas.py` | coverage factor true/false cases | M | S3-4.1 |
| **S3-4.4** | Frontend: type `risk_factors`, render factor breakdown in ImpactPage (collapsible) | `types/api.ts`, `pages/ImpactPage.tsx` | `tsc`/build | M | S3-4.3 |
| **S3-4.5** | Snapshot existing fixture scores before/after; explain any deliberate change in the phase report | `tests/test_graph.py`, `tests/test_api.py` | regression | S | S3-4.2 |

**Phase exit:** one threshold definition; every score decomposes into points that sum to it.

---

## 5. Phase 3.5 — Analysis completeness and reporting

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-5.1** | Preserve raw and unresolved import specifiers on `FileInfo` (optional fields); no change to resolved `imports` | `scanner.py`, `schemas.py` | scanner tests for external/missing imports | M | — |
| **S3-5.2** | Emit `unresolved` insight (grouped, capped) and a `kind="package"` / external view if adopted; do not add package nodes to the impact graph | `graph.py`, `repository.py`, `schemas.py` | insight tests; impact counts unchanged | M | S3-5.1 |
| **S3-5.3** | Reconstruct `dependency_path` from the reverse-BFS predecessor map; remove per-file shortest-path BFS | `graph.py`, `repository.py` | paths equal current output on all fixtures | M | S3-2.2 |
| **S3-5.4** | Transitive test mapping with priority tiers + suggested command (`pytest path`, `npm test -- path`) | `repository.py`, `schemas.py` | transitive test found; command format | M | S3-5.3 |
| **S3-5.5** | Insights UI: show cycle groups, unresolved imports, and truncation state | `InsightsPage.tsx`, `types/api.ts` | `tsc`/build; manual check | M | S3-5.2 |
| **S3-5.6** | Correct README claims (test count, external nodes, AI) and document unresolved semantics | `README.md` | n/a | S | S3-5.2 |

**Phase exit:** no silent import loss; impact paths cost O(E) total; recommendations cover transitive tests.

---

## 6. Phase 3.6 — Graph scalability and frontend cleanup

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-6.1** | Filter by toggling Cytoscape visibility/classes; remove `categoryFilter` from the rebuild effect deps | `pages/GraphPage.tsx` | store/behaviour test; manual | M | — |
| **S3-6.2** | Gate `separateOverlaps` behind a node threshold or remove it in favour of layout spacing | `GraphPage.tsx` | layout on 500-node fixture (manual) | S | S3-6.1 |
| **S3-6.3** | Lazy-load the graph page and Cytoscape; configure manual chunks; verify main chunk < 500 kB | `App.tsx`, `vite.config.ts` | build size check | M | S3-6.1 |
| **S3-6.4** | Delete `components/graph/CytoscapeGraph.tsx`, `useCytoscapeControls`, unused helpers/`cytoscape-elk` type shim if unused | graph components, `types/`, `package.json` | `tsc`/build | S | S3-6.3 |
| **S3-6.5** | Inspector: label imports vs dependents correctly; fetch file info on import click | `FileInspector.tsx`, `GraphPage.tsx` | store test; manual | M | — |
| **S3-6.6** | Error boundary around views; scope `searchQuery` per view | `App.tsx`, `store/appStore.ts`, `TopNav.tsx`, `OverviewPage.tsx` | store test | M | — |
| **S3-6.7** | Apply category shapes via data mapping, or amend FR-3 and delete `CATEGORY_SHAPES` | `GraphPage.tsx`, `graphUtils.ts`, `.kiro/specs` | manual | S | — |

**Phase exit:** filter changes do not relayout; bundle target met; no dead graph component; inspector labels match the data model.

---

## 7. Phase 3.7 — Import-extraction accuracy

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-7.1** | Comment/string/template stripper before TS regex extraction (single pass, no dependency) | `scanner.py` | commented, block-commented, string, template, regex-literal cases | L | — |
| **S3-7.2** | Resolve `from . import name` / `from ..pkg import name` via `ImportFrom.names`; avoid package `__init__` self-edges | `scanner.py` | alias, multi-name, package cases | M | — |
| **S3-7.3** | Anchor test/entry/category patterns to segments/basenames; add negative cases (`latest_version.ts`, `src/services/index.ts`) | `scanner.py` | 6 positive + 6 negative | M | — |
| **S3-7.4** | tsconfig: fix `baseUrl` normalization, support `extends` (depth-capped), tolerate JSONC, try all `paths` targets in order | `scanner.py` | one test per variant | L | — |
| **S3-7.5** | Load `.env` explicitly or document `--env-file`; default DB path anchored to `backend/` | `main.py`, `repository.py`, `.env.example`, `README.md` | env override + CWD-independence tests | S | S3-3.1 |
| **S3-7.6** | Extraction before/after table on the integration fixture and demo repo; update expectations deliberately | `tests/test_integration.py`, phase report | regression | M | S3-7.1–4 |

**Phase exit:** documented 12-case table passes; no false test classification; edges change only where justified.

---

## 8. Phase 3.8 — Test, CI and contract hardening

| ID | Task | Files | Tests | Est | Depends on |
|----|------|-------|-------|-----|-----------|
| **S3-8.1** | Add Vitest + RTL (dev-only); `vitest.config.ts`; `npm test` script | `package.json`, config | one smoke test | M | — |
| **S3-8.2** | Frontend tests: `graphUtils` colour/badge mapping, risk formatting, store transitions, HTML report escaping | new `*.test.ts(x)` | ~10 tests | M | S3-8.1 |
| **S3-8.3** | `response_model` for `/tests/recommendations`, `/report`, `/insights`; use `ErrorResponse` everywhere; OpenAPI contract test | `routes.py`, `schemas.py` | schema/status tests | M | S3-2.5 |
| **S3-8.4** | Repository facade: no `_CACHE` access in routes; single `ensure_loaded`; request-id middleware + structured log field | `routes.py`, `repository.py`, `main.py` | facade tests; no `_CACHE` in routes (grep gate) | M | S3-3.3 |
| **S3-8.5** | Tighten permissive tests: `test_demo_load` (no blanket 500), traversal (explicit status), `test_upload_valid_zip` (assert, don't return) | `tests/test_api.py` | rewritten tests | S | — |
| **S3-8.6** | CI workflow: backend pytest, frontend type-check, frontend tests, build; `slow` marker excluded by default | `.github/workflows/ci.yml`, `pytest.ini`/`pyproject` config | CI green | M | S3-8.1–5 |
| **S3-8.7** | Dependency hygiene: remove `recharts`/`aiofiles`/unused ELK, add ESLint devDependency or delete the lint script | `package.json`, `requirements*.txt` | build + install check | S | S3-6.4 |

**Phase exit:** CI enforces every guarantee above; no vacuous pass remains.

---

## 9. Critical path and sequencing

```
S3-1.1 → S3-1.2 → S3-1.3 → S3-1.4/1.5
                      │
                      ▼
S3-2.1 → S3-2.2 ──────┼──────────────► S3-4.1 → S3-4.2 → S3-4.3 → S3-4.4
S3-2.3 → S3-2.4 → S3-2.5
                      │
                      ▼
S3-3.1 → S3-3.2 → S3-3.3 → S3-3.4 → S3-3.6 → S3-3.7
                      │        └────► S3-3.5, S3-3.8
                      ▼
S3-5.1 → S3-5.2 → S3-5.5
S3-5.3 → S3-5.4
                      ▼
S3-6.1 → S3-6.3 → S3-6.4
S3-6.5, S3-6.6, S3-6.7 (parallel)
                      ▼
S3-7.x (parallel with 3.6, but after 3.3 for S3-7.5)
                      ▼
S3-8.x (start S3-8.1 early; consolidate at the end)
```

Parallelisable: S3-2.3/2.4 (upload) with S3-2.1/2.2 (execution); S3-5.1/5.2 (scanner insight) with S3-5.3/5.4 (impact paths); all of S3-6 except 6.3/6.4 ordering; all of S3-7.

Do not parallelise: S3-1.x (all touch the cycle payload), S3-3.1–3.3 (schema evolution), S3-4.1–4.3 (single scoring path).

---

## 10. Estimate summary

| Phase | Tasks | Estimate |
|-------|-------|----------|
| 3.1 Cycle & scan safety | 5 | ~3 days |
| 3.2 Execution & upload limits | 6 | ~4 days |
| 3.3 Persistence & repo management | 8 | ~8 days |
| 3.4 Risk score v2 | 5 | ~4 days |
| 3.5 Analysis completeness | 6 | ~5 days |
| 3.6 Graph scalability & cleanup | 7 | ~5 days |
| 3.7 Extraction accuracy | 6 | ~6 days |
| 3.8 Test & CI hardening | 7 | ~5 days |
| **Total** | **50** | **~40 working days (8 weeks)** |

Ranges exclude review cycles and any UI redesign. Stage 3.1–3.4 alone (the "trustworthy core") is roughly 3–4 weeks and delivers the P0s.

---

## 11. First task — detailed plan

**S3-1.1 (test-first, ~2–3 h) → S3-1.2 (~1 day)**

### S3-1.1 — Pin current cycle behaviour and prove the defect

1. In `backend/tests/test_graph.py`, add a `TestCycleGroupsCharacterization` class covering:
   * self-loop (`A → A`),
   * 2-node cycle,
   * 3-node cycle,
   * two independent cycles,
   * acyclic graph returns no cycles,
   * deterministic ordering across two calls.
   Assert against the **current** `find_circular_dependencies` output so the tests pin today's contract.
2. Add `backend/tests/test_performance.py` with a `slow`-marked test that builds the dense 60-node graph used in the audit (ring + `i → 3i`) and asserts `find_circular_dependencies` returns within a generous budget (e.g. 2 s) with a bounded result size. **This test must fail against the current code** — that is the reproduction of P0-1.
3. Record the measured numbers in the task report (expected: ~1.25 M cycles, ~25 s).

### S3-1.2 — Capped SCC-based implementation

1. Add to `backend/app/services/graph.py`:

   ```python
   def find_cycle_groups(
       G: nx.DiGraph,
       max_cycles: int = 200,
       max_cycle_nodes: int = 25,
       time_budget_s: float = 2.0,
   ) -> dict:
       """Return {"groups": [...], "total_cycles": int, "truncated": bool}."""
   ```

   * Compute `nx.strongly_connected_components(G)`; keep components with `len > 1` plus self-loops.
   * Inside each cyclic component, enumerate representative simple cycles with the caps and a wall-clock check between iterations; set `truncated` when a cap is hit.
   * Sort group members and groups deterministically.
   * Never build an unbounded list.
2. Reimplement `find_circular_dependencies(G)` as a compatibility wrapper returning the flat list derived from the groups (bounded), so existing callers and tests keep working in this task.
3. Do **not** change `repository.py` yet (S3-1.3 owns the payload/count semantics). This keeps the task independently reviewable.

### Acceptance for the first slice

* New characterization tests pass before and after.
* The dense 60-node budget test fails before, passes after, with a bounded result.
* Existing 119 backend tests still pass.
* No other module changed.

### Commands

```bash
cd backend && python -m pytest tests/test_graph.py tests/test_performance.py -q
cd backend && python -m pytest tests/ -q
```

---

## 12. Open decisions requiring approval before implementation

1. **Cycle count semantics.** Is `circular_dependency_count` allowed to mean "number of cyclic components" instead of "number of simple cycles"? (Recommended: yes, with `total_cycles` added.) This is the only user-visible number that must change.
2. **Persistence scope.** Store the full file map + edges (recommended, enables restart) or only enough to rebuild by re-reading the original ZIP (needs the ZIP retained)? Full payload is simpler and bounded by the existing scan limits.
3. **External packages.** Show them as separate nodes in the graph, or only as an unresolved/external insight? (Recommended: insight + optional separate list; do not mix them into the impact graph.)
4. **Upload processing model.** Keep synchronous-with-threadpool (recommended for now) or introduce an async scan job with polling? The latter is a larger API change.
5. **Frontend test tooling.** Approve Vitest + React Testing Library as dev-only dependencies (no runtime impact).
6. **Category shapes.** Implement per-category shapes or amend FR-3 and remove the unused mapping?

No implementation should begin before these are settled and the Stage 3 plan is approved.
