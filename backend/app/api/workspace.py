"""Plane B workspace file explorer, editor read/write, diff, and hypothesis endpoints."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.deps import get_app_settings, get_collector, get_session_or_404
from app.middleware import ensure_session_not_expired, resolve_jailed_path
from app.schemas.harness import HypothesisRequest
from app.telemetry import capture_repo_diff, compute_text_diff

router = APIRouter(prefix="/api/v1/sessions/{session_id}", tags=["workspace"])


class FileWriteRequest(BaseModel):
    path: str
    content: str


class FolderCreateRequest(BaseModel):
    path: str = Field(min_length=1, max_length=512)


class FileRenameRequest(BaseModel):
    old_path: str = Field(min_length=1, max_length=512)
    new_path: str = Field(min_length=1, max_length=512)


def _assert_not_git_path(root: Path, resolved: Path) -> None:
    """Reject any path targeting or traversing inside .git metadata."""
    if ".git" in resolved.relative_to(root).parts:
        raise HTTPException(status_code=403, detail="Direct access to .git metadata is forbidden")


def _build_file_tree(root: Path, current: Path) -> list[dict[str, object]]:
    nodes: list[dict[str, object]] = []
    for entry in sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if entry.name in {".git", "__pycache__", ".pytest_cache", "node_modules"}:
            continue
        rel = entry.relative_to(root).as_posix()
        if entry.is_dir():
            nodes.append(
                {
                    "name": entry.name,
                    "path": rel,
                    "type": "directory",
                    "children": _build_file_tree(root, entry),
                }
            )
        else:
            nodes.append({"name": entry.name, "path": rel, "type": "file"})
    return nodes


@router.get("/files")
async def list_workspace_files(session_id: str, request: Request) -> dict[str, object]:
    await get_session_or_404(session_id, request)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    if not repo_dir.is_dir():
        raise HTTPException(status_code=404, detail="Workspace directory not found")
    return {"tree": _build_file_tree(repo_dir, repo_dir)}


@router.get("/files/content")
async def read_workspace_file(
    session_id: str,
    request: Request,
    path: str = Query(..., min_length=1),
) -> dict[str, object]:
    await get_session_or_404(session_id, request)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    target = resolve_jailed_path(repo_dir, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {path}")

    content = target.read_text(encoding="utf-8", errors="replace")
    rel = target.relative_to(repo_dir.resolve()).as_posix()
    await get_collector(request).record(
        session_id=session_id,
        event_type="FILE_READ",
        payload={"path": rel},
    )
    return {
        "path": rel,
        "content": content,
        "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }


@router.put("/files/content")
async def write_workspace_file(
    session_id: str,
    payload: FileWriteRequest,
    request: Request,
) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    target = resolve_jailed_path(repo_dir, payload.path)

    before = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload.content, encoding="utf-8")

    rel = target.relative_to(repo_dir.resolve()).as_posix()
    diff_text, added, removed = compute_text_diff(rel, before, payload.content)
    await get_collector(request).record(
        session_id=session_id,
        event_type="FILE_EDIT",
        payload={
            "path": rel,
            "lines_added": added,
            "lines_removed": removed,
            "unified_diff": diff_text,
            "edit_source": "MANUAL",
        },
    )
    return {"path": rel, "lines_added": added, "lines_removed": removed}


@router.post("/files/folder", status_code=201)
async def create_workspace_folder(
    session_id: str,
    payload: FolderCreateRequest,
    request: Request,
) -> dict[str, object]:
    """Create a directory safely inside the candidate's Plane B path jail."""
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    target = resolve_jailed_path(repo_dir, payload.path)
    root = repo_dir.resolve()
    if target == root:
        raise HTTPException(status_code=403, detail="Cannot create workspace root directory")
    if target.exists() and target.is_file():
        raise HTTPException(status_code=409, detail=f"A file already exists at path: {payload.path}")

    target.mkdir(parents=True, exist_ok=True)
    rel = target.relative_to(root).as_posix()
    return {"path": rel, "created": True}


@router.delete("/files/content")
async def delete_workspace_file(
    session_id: str,
    request: Request,
    path: str = Query(..., min_length=1),
) -> dict[str, object]:
    """Delete a file or directory safely inside the candidate's Plane B path jail."""
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    target = resolve_jailed_path(repo_dir, path)
    root = repo_dir.resolve()
    if target == root:
        raise HTTPException(status_code=403, detail="Cannot delete workspace root directory")
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {path}")

    rel = target.relative_to(root).as_posix()
    if target.is_dir():
        shutil.rmtree(target)
        await get_collector(request).record(
            session_id=session_id,
            event_type="FILE_EDIT",
            payload={
                "path": rel,
                "lines_added": 0,
                "lines_removed": 0,
                "unified_diff": f"# Removed directory {rel}",
                "edit_source": "MANUAL",
            },
        )
    else:
        before = target.read_text(encoding="utf-8", errors="replace")
        target.unlink()
        diff_text, added, removed = compute_text_diff(rel, before, "")
        await get_collector(request).record(
            session_id=session_id,
            event_type="FILE_EDIT",
            payload={
                "path": rel,
                "lines_added": added,
                "lines_removed": removed,
                "unified_diff": diff_text,
                "edit_source": "MANUAL",
            },
        )
    return {"path": rel, "deleted": True}


@router.post("/files/rename")
async def rename_workspace_file(
    session_id: str,
    payload: FileRenameRequest,
    request: Request,
) -> dict[str, object]:
    """Rename or move a file or folder strictly inside the candidate's Plane B path jail."""
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    root = repo_dir.resolve()

    src = resolve_jailed_path(repo_dir, payload.old_path)
    dst = resolve_jailed_path(repo_dir, payload.new_path)
    if src == root or dst == root:
        raise HTTPException(status_code=403, detail="Cannot rename workspace root directory")
    _assert_not_git_path(root, src)
    _assert_not_git_path(root, dst)

    if not src.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {payload.old_path}")
    if dst == src:
        rel = src.relative_to(root).as_posix()
        return {"old_path": rel, "new_path": rel, "renamed": True}
    if dst.exists():
        raise HTTPException(status_code=409, detail=f"Destination already exists: {payload.new_path}")
    if src.is_dir() and dst.is_relative_to(src):
        raise HTTPException(status_code=400, detail="Cannot move a directory into itself")

    old_rel = src.relative_to(root).as_posix()
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    new_rel = dst.relative_to(root).as_posix()

    await get_collector(request).record(
        session_id=session_id,
        event_type="FILE_EDIT",
        payload={
            "path": new_rel,
            "lines_added": 0,
            "lines_removed": 0,
            "unified_diff": f"# Renamed {old_rel} -> {new_rel}",
            "edit_source": "MANUAL",
        },
    )
    return {"old_path": old_rel, "new_path": new_rel, "renamed": True}


@router.get("/diff")
async def get_workspace_diff(session_id: str, request: Request) -> dict[str, object]:
    await get_session_or_404(session_id, request)
    repo_dir = get_app_settings(request).workspace_repo_dir(session_id)
    snap = capture_repo_diff(repo_dir, base_ref="HEAD")
    return {
        "unified_diff": snap.unified_diff,
        "files_changed": snap.files_changed,
        "lines_added": snap.lines_added,
        "lines_removed": snap.lines_removed,
    }


@router.post("/hypothesis")
async def submit_hypothesis(
    session_id: str,
    payload: HypothesisRequest,
    request: Request,
) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    evt = await get_collector(request).record(
        session_id=session_id,
        event_type="HYPOTHESIS_SUBMITTED",
        payload=payload.model_dump(),
    )
    return {"event_id": evt.event_id, "recorded_at": evt.timestamp.isoformat()}
