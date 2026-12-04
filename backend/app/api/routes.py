"""FastAPI routes for PATCHPILOT."""
from __future__ import annotations

import json
import time
import logging
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..models.schemas import (
    ErrorResponse, GraphData, HealthResponse, ImpactRequest,
    ImpactSummary, RepositoryInfo, RepositoryListItem,
    ArchitectureInsights, ReportData, FileInfo,
)
from ..services import repository as repo_svc
from ..services.scanner import MAX_UPLOAD_BODY

logger = logging.getLogger(__name__)
router = APIRouter()
_start_time = time.time()


@router.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(
        status="ok",
        version="1.0.0",
        uptime_seconds=round(time.time() - _start_time, 2),
    )


@router.get("/repositories", response_model=List[RepositoryListItem])
async def list_repositories():
    return repo_svc.list_repositories()


@router.post("/repositories/upload", response_model=RepositoryInfo, status_code=status.HTTP_201_CREATED)
async def upload_repository(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    if not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only ZIP archives are supported")

    # Stream the upload body in bounded chunks so that an oversized body is
    # rejected without buffering the whole thing into memory first.
    # We read up to MAX_UPLOAD_BODY bytes; if there is any data beyond that
    # limit the request is rejected — regardless of Content-Length.
    _CHUNK_SIZE = 64 * 1024  # 64 KB
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(_CHUNK_SIZE)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > MAX_UPLOAD_BODY:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Upload exceeds the maximum allowed size of "
                    f"{MAX_UPLOAD_BODY // (1024 * 1024)} MB"
                ),
            )
        chunks.append(chunk)

    content = b"".join(chunks)
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    try:
        # Offload CPU-bound scan + graph build to a thread so the event loop stays free
        info = await run_in_threadpool(repo_svc.process_zip_upload, content, file.filename)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Upload error: {e}")
        raise HTTPException(status_code=500, detail="Failed to process repository archive")

    return info


@router.post("/repositories/demo", response_model=RepositoryInfo, status_code=status.HTTP_200_OK)
async def load_demo():
    try:
        info = await run_in_threadpool(repo_svc.load_demo_repository)
        return info
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Demo load error: {e}")
        raise HTTPException(status_code=500, detail="Failed to load demo repository")


@router.get("/repositories/{repository_id}", response_model=RepositoryInfo)
async def get_repository(repository_id: str):
    info = repo_svc.get_repository(repository_id)
    if not info:
        raise HTTPException(status_code=404, detail="Repository not found")
    return info


@router.get("/repositories/{repository_id}/graph", response_model=GraphData)
async def get_graph(repository_id: str):
    # Auto-load from DB cache on first request if not in memory
    if repository_id not in repo_svc._CACHE:
        # Check if it's the demo
        info = repo_svc.get_repository(repository_id)
        if info and info.is_demo:
            try:
                await run_in_threadpool(repo_svc.load_demo_repository)
            except Exception as e:
                raise HTTPException(status_code=503, detail=f"Could not reload demo: {e}")
        else:
            raise HTTPException(status_code=404, detail="Repository graph not in memory. Please re-upload.")

    graph_data = repo_svc.get_graph(repository_id)
    if not graph_data:
        raise HTTPException(status_code=404, detail="Graph not found")
    return graph_data


@router.get("/repositories/{repository_id}/files", response_model=List[FileInfo])
async def list_files(repository_id: str):
    files = repo_svc.get_all_files(repository_id)
    if not files and repository_id not in repo_svc._CACHE:
        raise HTTPException(status_code=404, detail="Repository not in memory")
    return list(files.values())


@router.get("/repositories/{repository_id}/files/{file_id:path}", response_model=FileInfo)
async def get_file(repository_id: str, file_id: str):
    file_info = repo_svc.get_file(repository_id, file_id)
    if not file_info:
        raise HTTPException(status_code=404, detail="File not found")
    return file_info


@router.post("/repositories/{repository_id}/impact", response_model=ImpactSummary)
async def compute_impact(repository_id: str, request: ImpactRequest):
    # Auto-reload demo if needed
    if repository_id not in repo_svc._CACHE:
        info = repo_svc.get_repository(repository_id)
        if info and info.is_demo:
            try:
                await run_in_threadpool(repo_svc.load_demo_repository)
            except Exception:
                pass

    result = await run_in_threadpool(repo_svc.compute_impact_analysis, repository_id, request.file_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Repository or file not found")
    return result


@router.get("/repositories/{repository_id}/insights", response_model=ArchitectureInsights)
async def get_insights(repository_id: str):
    if repository_id not in repo_svc._CACHE:
        info = repo_svc.get_repository(repository_id)
        if info and info.is_demo:
            try:
                await run_in_threadpool(repo_svc.load_demo_repository)
            except Exception:
                pass

    result = await run_in_threadpool(repo_svc.get_insights, repository_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Repository not found or not analyzed")
    return result


@router.get("/repositories/{repository_id}/tests/recommendations")
async def get_test_recommendations(repository_id: str, file_id: Optional[str] = None):
    if not file_id:
        raise HTTPException(status_code=400, detail="file_id query parameter is required")

    result = repo_svc.compute_impact_analysis(repository_id, file_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Repository or file not found")
    return {"recommendations": result.test_recommendations}


@router.get("/repositories/{repository_id}/report")
async def get_report(repository_id: str, file_id: Optional[str] = None):
    info = repo_svc.get_repository(repository_id)
    if not info:
        raise HTTPException(status_code=404, detail="Repository not found")

    graph_data = repo_svc.get_graph(repository_id)
    impact = None
    if file_id:
        impact = repo_svc.compute_impact_analysis(repository_id, file_id)
    insights = repo_svc.get_insights(repository_id)

    report = ReportData(
        repository=info,
        graph_summary={
            "total_nodes": graph_data.total_files if graph_data else 0,
            "total_edges": graph_data.total_edges if graph_data else 0,
        },
        impact_summary=impact,
        insights=insights,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
    return report
