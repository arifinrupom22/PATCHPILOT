<div align="center">

<img src="frontend/public/favicon.svg" width="112" height="112" alt="PATCHPILOT logo" />

# PATCHPILOT

### Intelligent Codebase Analysis

**Understand what changes before your code ships.**

<br />

[![Live app](https://img.shields.io/badge/Live%20app-Open-4CD7F6?style=flat-square)](https://kiro-patchpilot.netlify.app/)
[![API](https://img.shields.io/badge/API-Online-8B5CF6?style=flat-square)](https://patchpilot-ta06.onrender.com/)
[![Health](https://img.shields.io/badge/Health-Check-22C55E?style=flat-square)](https://patchpilot-ta06.onrender.com/api/health)
[![License](https://img.shields.io/badge/License-MIT-D2BBFF?style=flat-square)](LICENSE)

**Kiroween 2026 · Costume Contest**

</div>

## Live demo

| Service | Link |
| --- | --- |
| Web app | [PATCHPILOT — Intelligent Codebase Analysis](https://kiro-patchpilot.netlify.app/) |
| Backend API | [PATCHPILOT API](https://patchpilot-ta06.onrender.com/) |
| API health | [`/api/health`](https://patchpilot-ta06.onrender.com/api/health) |
| API documentation | [`/docs`](https://patchpilot-ta06.onrender.com/docs) |
| Source code | [github.com/arifinrupom22/PATCHPILOT](https://github.com/arifinrupom22/PATCHPILOT) |

## What is PATCHPILOT?

PATCHPILOT is a visual dependency graph and change-impact analysis workspace for modern codebases.

When a developer changes one file, the real risk is rarely limited to that file. A component can affect a service, a service can affect another module, and the tests that should be run may be difficult to identify. PATCHPILOT makes that chain visible before it becomes a failed build or a difficult review.

> If I change this file, what else should I worry about?

PATCHPILOT answers that question with a safe repository scanner, an interactive dependency graph, deterministic impact analysis, test recommendations, and architecture insights.

## Core capabilities

- **Repository scanning** — upload a ZIP archive or load the built-in demo repository.
- **Dependency graph** — visualize imports across TypeScript, JavaScript, JSX, TSX, and Python files.
- **Interactive exploration** — search, filter, zoom, pan, change layouts, and inspect files.
- **Change impact analysis** — identify changed, directly affected, indirectly affected, and test-related files.
- **Test recommendations** — surface the tests most relevant to the selected change.
- **Architecture insights** — detect circular dependencies, hotspots, fan-in/out, and isolated files.
- **Risk scoring** — calculate an explainable score from dependency relationships and impact signals.
- **Reports** — export machine-readable JSON and human-readable HTML reports.

## How it works

```text
Repository ZIP
      │
      ▼
Safe source scanner ──► import extraction ──► dependency graph
                                                  │
                                                  ▼
                       reversed-graph BFS ──► impact + tests + risk
```

The graph uses `A → B` to mean **A imports B**. For impact analysis, PATCHPILOT traverses the reversed graph to find which files depend on the selected file.

Uploaded source code is never executed. Archive paths, file sizes, file counts, compression ratios, and other upload boundaries are checked before analysis.

## Quick demo

1. Open the [live app](https://kiro-patchpilot.netlify.app/).
2. Click **Explore Graph** to load the demo repository.
3. Select a file from the dependency graph.
4. Open the file inspector and choose **Analyze Change Impact**.
5. Review the highlighted blast radius, recommended tests, risk score, and architecture insights.
6. Use **Report** to export the analysis.

You can also upload your own repository as a `.zip` file from the overview screen.

## API

The backend is a FastAPI service available at [patchpilot-ta06.onrender.com](https://patchpilot-ta06.onrender.com/).

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | API health and uptime |
| `GET` | `/api/repositories` | List scanned repositories |
| `POST` | `/api/repositories/demo` | Load the built-in demo repository |
| `POST` | `/api/repositories/upload` | Upload and analyze a ZIP archive |
| `GET` | `/api/repositories/{id}` | Repository metadata |
| `GET` | `/api/repositories/{id}/graph` | Dependency graph data |
| `GET` | `/api/repositories/{id}/files` | List repository files |
| `POST` | `/api/repositories/{id}/impact` | Calculate change impact |
| `GET` | `/api/repositories/{id}/insights` | Architecture insights |
| `GET` | `/api/repositories/{id}/report` | Generate an analysis report |

Interactive documentation is available at [`/docs`](https://patchpilot-ta06.onrender.com/docs).

## Built with Kiro

Kiro shaped the project from planning through implementation.

- **Specs** defined the product requirements, user flows, graph semantics, security boundaries, impact analysis, reporting, and performance expectations.
- **Steering documents** established the architecture, coding conventions, typed API boundaries, deterministic analysis rules, and security practices.
- **Hooks** run a TypeScript check when frontend source files are saved, keeping feedback close to the moment a change is made.

The project keeps these development artifacts in the root [`.kiro/`](.kiro/) directory.

## Technology

- React 18, TypeScript, Vite, and Tailwind CSS
- Cytoscape.js for interactive dependency graphs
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
git clone https://github.com/arifinrupom22/PATCHPILOT.git
cd PATCHPILOT
cd frontend
npm ci
cd ../backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### Start

```bash
# Terminal 1 — backend API
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — frontend workspace
cd frontend
npm run dev
```

Open `http://localhost:5173`.

For a separate frontend deployment, set:

```env
VITE_API_BASE_URL=https://patchpilot-ta06.onrender.com
```

## Validate

```bash
cd backend
python -m pytest tests/ -v
cd ../frontend
npm run type-check
npm run build
```

## Repository structure

```text
backend/app/main.py                 FastAPI application and CORS
backend/app/api/routes.py           REST API endpoints
backend/app/services/scanner.py     Safe archive scanning
backend/app/services/graph.py       Graph and impact algorithms
backend/app/services/repository.py  Repository storage and cache
frontend/src/pages/                 Workspace views
frontend/src/components/            Graph, inspector, navigation, and UI
frontend/src/services/api.ts        Typed API client
demo-repo/                           Built-in demo repository
.kiro/specs/                         Product requirements
.kiro/steering/                      Architecture and conventions
.kiro/hooks/                         Save-time validation workflow
```

## License

PATCHPILOT is open source under the [MIT License](LICENSE).

<div align="center">### Make the invisible impact visible.</div>
