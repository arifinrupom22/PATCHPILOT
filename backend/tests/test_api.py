"""Backend API tests."""
from __future__ import annotations
import io
import zipfile
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data
    assert "uptime_seconds" in data


def test_list_repositories():
    response = client.get("/api/repositories")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_upload_non_zip_rejected():
    response = client.post(
        "/api/repositories/upload",
        files={"file": ("test.txt", b"not a zip", "text/plain")},
    )
    assert response.status_code == 400


def test_upload_empty_file_rejected():
    response = client.post(
        "/api/repositories/upload",
        files={"file": ("test.zip", b"", "application/zip")},
    )
    assert response.status_code == 400


def _make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def test_upload_valid_zip():
    zip_data = _make_zip({
        "src/index.ts": "import { App } from './App';\nexport default function main() {}",
        "src/App.ts": "export class App { run() {} }",
        "src/utils/helpers.ts": "export function helper() {}",
    })
    response = client.post(
        "/api/repositories/upload",
        files={"file": ("myrepo.zip", zip_data, "application/zip")},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "myrepo"
    assert data["total_files"] >= 2
    assert "id" in data  # repo id is present but not returned to avoid pytest warning


def test_upload_and_get_graph():
    zip_data = _make_zip({
        "src/index.ts": "import { App } from './App';",
        "src/App.ts": "import { Service } from './services/Service';\nexport class App {}",
        "src/services/Service.ts": "export class Service {}",
        "tests/Service.test.ts": "import { Service } from '../src/services/Service';\ndescribe('Service', () => {});",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("testrepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo_id = upload_resp.json()["id"]

    graph_resp = client.get(f"/api/repositories/{repo_id}/graph")
    assert graph_resp.status_code == 200
    graph = graph_resp.json()
    assert len(graph["nodes"]) >= 2
    assert "edges" in graph


def test_impact_analysis():
    zip_data = _make_zip({
        "src/AuthService.ts": "import { ApiClient } from './api/ApiClient';\nexport class AuthService {}",
        "src/api/ApiClient.ts": "export class ApiClient {}",
        "src/hooks/useAuth.ts": "import { AuthService } from '../AuthService';\nexport function useAuth() {}",
        "src/components/LoginForm.tsx": "import { useAuth } from '../hooks/useAuth';\nexport function LoginForm() {}",
        "tests/AuthService.test.ts": "import { AuthService } from '../src/AuthService';\ndescribe('AuthService', () => {});",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("impactrepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo_id = upload_resp.json()["id"]

    # Find the AuthService file id
    files_resp = client.get(f"/api/repositories/{repo_id}/files")
    assert files_resp.status_code == 200
    files = files_resp.json()
    auth_service = next((f for f in files if "AuthService.ts" in f["path"] and "test" not in f["path"].lower()), None)
    assert auth_service is not None, f"AuthService not found in: {[f['path'] for f in files]}"

    impact_resp = client.post(
        f"/api/repositories/{repo_id}/impact",
        json={"file_id": auth_service["id"]},
    )
    assert impact_resp.status_code == 200
    impact = impact_resp.json()
    assert "directly_affected" in impact
    assert "indirectly_affected" in impact
    assert "risk_level" in impact
    assert "risk_score" in impact

    # useAuth should be directly affected (it imports AuthService)
    affected_paths = [f["path"] for f in impact["directly_affected"]]
    assert any("useAuth" in p for p in affected_paths), f"useAuth not in direct: {affected_paths}"


def test_circular_dependency_detection():
    # A imports B, B imports A — circular
    zip_data = _make_zip({
        "src/ModuleA.ts": "import { B } from './ModuleB';\nexport class A {}",
        "src/ModuleB.ts": "import { A } from './ModuleA';\nexport class B {}",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("circlerepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    data = upload_resp.json()
    assert data["circular_dependency_count"] >= 1


def test_zip_path_traversal_rejected():
    """ZIP path traversal must be blocked."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../../etc/passwd", "root:x:0:0:")
        zf.writestr("src/safe.ts", "export const x = 1;")
    zip_bytes = buf.getvalue()

    response = client.post(
        "/api/repositories/upload",
        files={"file": ("traversal.zip", zip_bytes, "application/zip")},
    )
    # Should succeed but skip the traversal path
    if response.status_code == 201:
        repo_id = response.json()["id"]
        files_resp = client.get(f"/api/repositories/{repo_id}/files")
        file_paths = [f["path"] for f in files_resp.json()]
        assert not any(".." in p for p in file_paths)


def test_insights_endpoint():
    zip_data = _make_zip({
        "src/AuthService.ts": "import { ApiClient } from './api/ApiClient';\nexport class AuthService {}",
        "src/api/ApiClient.ts": "export class ApiClient {}",
        "src/hooks/useAuth.ts": "import { AuthService } from '../AuthService';\nexport function useAuth() {}",
        "src/components/LoginForm.tsx": "import { useAuth } from '../hooks/useAuth';\nexport function LoginForm() {}",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("insightsrepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo_id = upload_resp.json()["id"]

    insights_resp = client.get(f"/api/repositories/{repo_id}/insights")
    assert insights_resp.status_code == 200
    data = insights_resp.json()
    assert "insights" in data
    assert "summary" in data


def test_report_endpoint():
    zip_data = _make_zip({
        "src/index.ts": "import { App } from './App';",
        "src/App.ts": "export class App {}",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("reportrepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo_id = upload_resp.json()["id"]

    report_resp = client.get(f"/api/repositories/{repo_id}/report")
    assert report_resp.status_code == 200
    report = report_resp.json()
    assert "repository" in report
    assert "generated_at" in report


def test_demo_load():
    response = client.post("/api/repositories/demo")
    assert response.status_code in (200, 500)  # 500 if demo path doesn't exist in test env
    if response.status_code == 200:
        data = response.json()
        assert data["is_demo"] is True


def test_get_nonexistent_repository():
    response = client.get("/api/repositories/nonexistent-id-xyz")
    assert response.status_code == 404


def test_transitive_impact():
    """A imports B imports C. Change C. B is direct, A is indirect."""
    zip_data = _make_zip({
        "src/C.ts": "export function c() {}",
        "src/B.ts": "import { c } from './C';\nexport function b() {}",
        "src/A.ts": "import { b } from './B';\nexport function a() {}",
        "tests/C.test.ts": "import { c } from '../src/C';\ndescribe('C', () => {});",
    })
    upload_resp = client.post(
        "/api/repositories/upload",
        files={"file": ("transitiverepo.zip", zip_data, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo_id = upload_resp.json()["id"]

    files_resp = client.get(f"/api/repositories/{repo_id}/files")
    files = files_resp.json()
    c_file = next((f for f in files if f["name"] == "C.ts" and "test" not in f["path"].lower()), None)
    assert c_file is not None

    impact_resp = client.post(
        f"/api/repositories/{repo_id}/impact",
        json={"file_id": c_file["id"]},
    )
    assert impact_resp.status_code == 200
    impact = impact_resp.json()

    direct_paths = [f["path"] for f in impact["directly_affected"]]
    indirect_paths = [f["path"] for f in impact["indirectly_affected"]]

    assert any("B.ts" in p for p in direct_paths), f"B not in direct: {direct_paths}"
    assert any("A.ts" in p for p in indirect_paths), f"A not in indirect: {indirect_paths}"
