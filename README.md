<div align="center">

<img src="frontend/public/favicon.svg" width="104" height="104" alt="PATCHPILOT logo" />

# PATCHPILOT

### See the blast radius before your code ships.

**An intelligent dependency graph and change-impact workspace for modern codebases.**

<br />

![PATCHPILOT preview](frontend/public/assets/hero-dependency-core.jpg)

<br />

**Kiroween 2026 · Costume Contest**

</div>

## The idea

Changing one file can quietly break a chain of modules, services, and tests. Developers usually discover that blast radius only after a failed build or a painful code review.

PATCHPILOT makes that invisible risk visible. Upload a repository, explore its dependency graph, select a changed file, and immediately see which parts of the codebase are directly or indirectly affected.

It is a calm, visual workspace for answering one important question:

> If I change this file, what else should I worry about?

## What it does

- **Maps dependencies** across TypeScript, JavaScript, JSX, TSX, and Python files.
- **Visualizes architecture** as an interactive graph with module categories, search, filters, zoom, pan, and layout controls.
- **Calculates change impact** using a reversed dependency graph and breadth-first traversal.
- **Separates risk levels** into changed, direct, indirect, and test-related files.
- **Recommends tests** based on the affected modules and their dependents.
- **Finds architectural signals** including cycles, hotspots, high fan-in/out, and isolated files.
- **Exports reports** as JSON for machines and styled HTML for people.

## A five-second tour

1. Open PATCHPILOT and choose **Explore Graph** or upload a repository ZIP.
2. Select a file from the graph or file inspector.
3. Choose **Analyze Change Impact**.
4. Follow the highlighted blast radius from the changed file to its dependents.
5. Review the recommended tests, risk score, architecture insights, or export a report.

The included demo repository makes the complete flow available immediately.

## Why the interface feels different

The interface is intentionally designed as a dark, atmospheric developer workspace: a dependency-core hero visual, glass panels, restrained violet/cyan accents, focused navigation, and a graph that keeps the relationships at the center of the screen.

The visual language is not decoration layered on top of analysis. It helps users move from overview → graph → inspector → impact → report without losing context.

## How the analysis works

```text
Repository ZIP
     │
     ▼
Safe source scanner ──► import extraction ──► directed dependency graph
                                                   │
                                                   ▼
                         reversed-graph BFS ──► impact + tests + risk
```

The graph uses `A → B` to mean “A imports B”. When `B` changes, PATCHPILOT traverses the reversed graph to find the files that depend on it. Risk scoring is deterministic and explainable: direct impact, transitive impact, dependency centrality, cycles, and test coverage all contribute to the result.

Uploaded archives are never executed. ZIP path traversal, oversized files, excessive file counts, and suspicious compression ratios are rejected before analysis.

## Built with Kiro

Kiro was used throughout the build as the project’s development system—not only as a chat window.

### Spec-driven development

The product was structured from [`patchpilot-requirements.md`](.kiro/specs/patchpilot-requirements.md). The spec captured the user journey, graph semantics, security boundaries, impact analysis, test recommendations, reporting, performance expectations, and usability requirements before implementation.

That gave the project a stable contract while the scanner, graph algorithms, API, and interface evolved together.

### Steering

The architecture and coding conventions in [`.kiro/steering/`](.kiro/steering/) kept implementation decisions consistent:

- thin API routes with service-layer logic;
- strict TypeScript and typed API boundaries;
- deterministic graph semantics and risk scoring;
- no execution of uploaded code;
- explicit loading, error, and empty states;
- tests around every security boundary.

### Hooks

The [on-save hook](.kiro/hooks/on-save.json) runs a TypeScript check whenever a frontend source file is saved. This catches type regressions while the interface is being shaped, instead of waiting until the end of a feature.

### The result

Kiro’s specs gave the project direction, steering gave it consistency, and hooks gave it a fast feedback loop. The final result is a working end-to-end product rather than a collection of disconnected screens.

## Technology

- React 18, TypeScript, Vite, and Tailwind CSS
- Cytoscape.js for graph visualization
- FastAPI and Python 3.11+
- NetworkX for graph algorithms
- Python AST and source heuristics for import extraction
- SQLite for scan history

## Run locally

### Requirements

- Node.js 18+ and npm 9+
- Python 3.11+

### Install

```bash
git clone <your-public-repository-url>
cd PATCHPILOT

cd frontend
npm ci

cd ../backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### Start

```bash
# Terminal 1 — API
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — workspace
cd frontend
npm run dev
```

Open `http://localhost:5173`.

## Validate

```bash
cd backend
python -m pytest tests/ -v

cd ../frontend
npm run type-check
npm run build
```

## Repository map

```text
backend/app/main.py                 API application and lifecycle
backend/app/api/routes.py           repository and analysis endpoints
backend/app/services/scanner.py     safe archive scanning and import extraction
backend/app/services/graph.py       graph, impact, and risk algorithms
backend/app/services/repository.py  scan history and repository cache
frontend/src/pages/                 workspace views
frontend/src/components/            graph, inspector, navigation, and UI
frontend/src/services/api.ts        typed API client
demo-repo/                           built-in demo project
.kiro/specs/                         product requirements
.kiro/steering/                      architecture and coding conventions
.kiro/hooks/                         save-time validation workflow
```

## Open source

PATCHPILOT is released under the [MIT License](LICENSE). The repository includes its source code, assets, tests, setup instructions, and the root `.kiro` directory required to understand how the project was developed.

<div align="center">

<br />

### Make the invisible impact visible.

</div>
