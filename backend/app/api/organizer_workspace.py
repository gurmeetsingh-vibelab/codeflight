"""Organizer Workspace Studio endpoints for Plane A repo staging, editing, upload, and defect injection."""

from __future__ import annotations

import asyncio
import inspect
import io
import json
import stat
import threading
import zipfile
from collections.abc import AsyncIterator
from contextlib import suppress
from pathlib import Path, PurePosixPath
from typing import Annotated

from fastapi import (
    APIRouter,
    Body,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import get_app_settings, get_repo
from app.chaos import SyntaxGuardError, inject_incident
from app.config import Settings
from app.ingestion import (
    GitOperationError,
    IngestionError,
    ValidationError,
    commit_checkpoint,
    get_commit_diff,
    has_uncommitted_changes,
    ingest_into_directory,
    initialize_clean_baseline,
    remove_tree_safely,
    reset_to_baseline_commit,
)
from app.logging_utils import get_logger
from app.memory import (
    WorkspaceGuardrails,
    WorkspaceMemoryState,
    WorkspaceMemoryUpdateRequest,
    compute_workspace_context_metrics,
    load_workspace_memory,
    reconcile_workspace_memory_with_repo,
    reset_workspace_memory,
    save_workspace_memory,
    update_workspace_memory,
    workspace_memory_path,
)
from app.middleware import resolve_jailed_path
from app.organizer_agent import (
    AgentStepCitation,
    OrganizerAgentCancelRequest,
    OrganizerAgentChatRequest,
    OrganizerAgentChatResponse,
    OrganizerAgentMessage,
    clear_agent_history,
    history_file_path,
    load_agent_history,
    load_or_build_assessment_dossier,
    run_cancellation_registry,
    run_organizer_workspace_agent,
    save_agent_history,
    save_assessment_dossier,
)
from app.persistence.base import SessionRepository
from app.schemas.assessment import AssessmentConfig
from app.schemas.common import new_uuid
from app.schemas.incident import GroundTruthIncident

logger = get_logger("api.organizer_workspace", plane="PLANE_A")

router = APIRouter(
    prefix="/api/v1/organizer/assessments/{assessment_id}",
    tags=["organizer-workspace"],
)

IGNORED_TREE_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})
IGNORED_UPLOAD_DIRS = frozenset(
    {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "__MACOSX"}
)


class StagedFileWriteRequest(BaseModel):
    """Payload to write or create a file inside the Organizer's staged repository."""

    path: str = Field(min_length=1, max_length=512)
    content: str


class StagedFolderCreateRequest(BaseModel):
    """Payload to create a directory inside the Organizer's staged repository."""

    path: str = Field(min_length=1, max_length=512)


class StageInjectRequest(BaseModel):
    """Optional Organizer instructions overriding/supplementing Scenario & Defect Injection."""

    injection_instructions: str = Field(default="", max_length=4000)


def staged_assessment_dir(settings: Settings, assessment_id: str) -> Path:
    """Return Plane A directory for a single assessment's staged artifacts."""
    cleaned = (assessment_id or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
        raise HTTPException(status_code=400, detail="Invalid assessment_id")
    root = (settings.plane_a_root / "assessments").resolve()
    target = (root / cleaned).resolve()
    if not target.is_relative_to(root) or target == root:
        raise HTTPException(status_code=400, detail="Invalid assessment_id")
    return target


def staged_repo_dir(settings: Settings, assessment_id: str) -> Path:
    """Return Plane A staged repository path for an assessment."""
    return (staged_assessment_dir(settings, assessment_id) / "repo").resolve()


def staged_ground_truth_dir(settings: Settings, assessment_id: str) -> Path:
    """Return Plane A staged ground-truth directory for an assessment."""
    return (staged_assessment_dir(settings, assessment_id) / "ground_truth").resolve()


async def _get_assessment_or_404(assessment_id: str, request: Request) -> AssessmentConfig:
    repo = get_repo(request)
    assessments = await repo.list_assessments(limit=500)
    assessment = next((a for a in assessments if a.assessment_id == assessment_id), None)
    if assessment is None:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")
    return assessment


def _resolve_staged_path(repo_dir: Path, raw_path: str) -> Path:
    """Strictly jail a relative path inside the staged repo, rejecting .., .git, and symlinks."""
    if not raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="Invalid file path")

    normalized = raw_path.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if any(part == ".." for part in parts):
        raise HTTPException(
            status_code=403,
            detail="Path traversal segments ('..') are strictly forbidden",
        )
    if normalized.startswith("/") or (parts and ":" in parts[0]):
        raise HTTPException(status_code=403, detail="Absolute paths are strictly forbidden")

    root = repo_dir.resolve()
    candidate = resolve_jailed_path(repo_dir, normalized)
    rel_parts = candidate.relative_to(root).parts
    if ".git" in rel_parts:
        raise HTTPException(status_code=403, detail="Direct access to .git metadata is forbidden")

    # Reject symlinks along the un-resolved path chain inside repo_dir.
    probe = root
    for part in rel_parts:
        probe = probe / part
        if probe.is_symlink():
            raise HTTPException(status_code=403, detail="Symbolic links are strictly forbidden")

    return candidate


def _sanitize_upload_relative_path(raw_path: str) -> str | None:
    """Sanitize a browser/zip relative path.

    Raises HTTP 400 on traversal/absolute/null-byte paths.
    Returns None for ignored build/VCS directories or empty directory markers.
    """
    if not raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="Invalid upload file path")

    normalized = raw_path.replace("\\", "/").strip()
    if not normalized:
        raise HTTPException(status_code=400, detail="Empty upload file path")
    if normalized.startswith("/"):
        raise HTTPException(
            status_code=400,
            detail=f"Absolute upload path rejected: {raw_path!r}",
        )
    if normalized.endswith("/"):
        return None

    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if not parts:
        return None
    if ":" in parts[0]:
        raise HTTPException(
            status_code=400,
            detail=f"Drive-qualified upload path rejected: {raw_path!r}",
        )
    if any(part == ".." for part in parts):
        raise HTTPException(
            status_code=400,
            detail=f"Path traversal rejected in upload: {raw_path!r}",
        )
    if any(part in IGNORED_UPLOAD_DIRS for part in parts):
        return None

    return "/".join(parts)


def _build_file_tree(root: Path, current: Path) -> list[dict[str, object]]:
    nodes: list[dict[str, object]] = []
    if not current.is_dir():
        return nodes
    for entry in sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if entry.name in IGNORED_TREE_DIRS or entry.is_symlink():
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


def _extract_zip_entries(raw_zip: bytes, max_total_bytes: int) -> list[tuple[str, bytes]]:
    """Validate and extract sanitized (relative_path, data) pairs from a zip archive."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_zip))
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Invalid or corrupted .zip archive") from exc

    extracted: list[tuple[str, bytes]] = []
    total_bytes = 0
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                # Still validate directory entry path for traversal attempts.
                raw_dir = info.filename.rstrip("/")
                if raw_dir:
                    _sanitize_upload_relative_path(f"{raw_dir}/placeholder")
                continue

            # Reject symlinks encoded in POSIX zip external attributes.
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise HTTPException(
                    status_code=400,
                    detail=f"Symbolic link rejected in archive: {info.filename!r}",
                )

            sanitized = _sanitize_upload_relative_path(info.filename)
            if sanitized is None:
                continue

            total_bytes += info.file_size
            if total_bytes > max_total_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Uploaded archive exceeds maximum allowed repository size",
                )

            data = zf.read(info)
            extracted.append((sanitized, data))

    return extracted


def _strip_common_top_level_dir(
    entries: list[tuple[str, bytes]],
) -> list[tuple[str, bytes]]:
    """Strip a single redundant wrapper folder if every uploaded path shares it."""
    if not entries:
        return entries
    split_paths = [rel_path.split("/") for rel_path, _ in entries]
    if all(len(parts) >= 2 for parts in split_paths) and len({parts[0] for parts in split_paths}) == 1:
        return [
            ("/".join(parts[1:]), data)
            for parts, (_, data) in zip(split_paths, entries, strict=True)
        ]
    return entries


def _write_staged_upload_and_commit(repo_dir: Path, entries: list[tuple[str, bytes]]) -> str:
    """Replace staged repo contents with validated uploaded entries and commit baseline-clean."""
    remove_tree_safely(repo_dir)
    repo_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in entries:
        target = _resolve_staged_path(repo_dir, rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return initialize_clean_baseline(repo_dir)


def _load_staged_ground_truth(gt_dir: Path) -> GroundTruthIncident | None:
    gt_file = gt_dir / "GroundTruthIncident.json"
    if not gt_file.is_file():
        return None
    return GroundTruthIncident.model_validate_json(gt_file.read_text(encoding="utf-8"))


async def _hydrate_organizer_memory(
    repo: SessionRepository,
    assessment_id: str,
    stage_dir: Path,
) -> WorkspaceMemoryState:
    """Load Plane A workspace memory, hydrating from Cloud Run repository if local file is missing."""
    mem_path = workspace_memory_path(stage_dir)
    if mem_path.is_file():
        return await asyncio.to_thread(load_workspace_memory, stage_dir)
    stored = await repo.get_organizer_memory(assessment_id)
    if stored is not None:
        try:
            state = WorkspaceMemoryState.model_validate(stored)
        except ValueError:
            state = WorkspaceMemoryState()
        return await asyncio.to_thread(save_workspace_memory, stage_dir, state)
    return WorkspaceMemoryState()


async def _mirror_organizer_memory(
    repo: SessionRepository,
    assessment_id: str,
    state: WorkspaceMemoryState,
) -> None:
    """Mirror Plane A workspace memory to the persistence repository for Cloud Run durability."""
    await repo.save_organizer_memory(assessment_id, state.model_dump(mode="json"))


async def _hydrate_organizer_history(
    repo: SessionRepository,
    assessment_id: str,
    stage_dir: Path,
) -> list[OrganizerAgentMessage]:
    """Load Plane A agent chat history, hydrating from repository if local file is missing."""
    hist_path = history_file_path(stage_dir)
    if hist_path.is_file():
        return await asyncio.to_thread(load_agent_history, stage_dir)
    stored = await repo.get_organizer_history(assessment_id)
    if stored is not None:
        hydrated: list[OrganizerAgentMessage] = []
        for item in stored:
            try:
                hydrated.append(OrganizerAgentMessage.model_validate(item))
            except ValueError:
                continue
        if hydrated:
            await asyncio.to_thread(save_agent_history, stage_dir, hydrated)
        return hydrated
    return []


async def _mirror_organizer_history(
    repo: SessionRepository,
    assessment_id: str,
    messages: list[OrganizerAgentMessage],
) -> None:
    """Mirror Plane A agent chat history to the persistence repository for Cloud Run durability."""
    await repo.save_organizer_history(
        assessment_id,
        [m.model_dump(mode="json") for m in messages],
    )


@router.post("/stage/init")
async def init_staged_workspace(assessment_id: str, request: Request) -> dict[str, object]:
    """Initialize/clone an assessment repository into the Organizer's Plane A staged workspace."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)

    try:
        await asyncio.to_thread(remove_tree_safely, gt_dir)
        baseline_sha = await asyncio.to_thread(
            ingest_into_directory,
            target_dir=repo_dir,
            source_type=assessment.repo_source_type,
            source_ref=assessment.repo_source_ref,
            settings=settings,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (IngestionError, GitOperationError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    reconciled_mem = await asyncio.to_thread(
        reconcile_workspace_memory_with_repo,
        stage_dir,
        repo_dir,
        repo_replaced=True,
    )
    await asyncio.to_thread(clear_agent_history, stage_dir)
    await _mirror_organizer_memory(repo, assessment_id, reconciled_mem)
    await _mirror_organizer_history(repo, assessment_id, [])

    assessment.staged_ready = True
    assessment.scenario_injected = False
    await repo.save_assessment(assessment)

    return {
        "staged_ready": True,
        "scenario_injected": False,
        "baseline_commit_sha": baseline_sha,
        "tree": _build_file_tree(repo_dir, repo_dir),
    }


@router.post("/stage/upload")
async def upload_staged_workspace(
    assessment_id: str,
    request: Request,
    files: Annotated[list[UploadFile], File()],
    relative_paths: Annotated[list[str] | None, Form()] = None,
) -> dict[str, object]:
    """Upload a full project folder (webkitdirectory) or a single .zip archive into Plane A staging."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    if not files:
        raise HTTPException(status_code=400, detail="At least one file must be uploaded")

    rel_paths = relative_paths or []
    max_total_bytes = settings.max_repo_size_mb * 1024 * 1024
    validated_entries: list[tuple[str, bytes]] = []

    is_single_zip = len(files) == 1 and (files[0].filename or "").lower().endswith(".zip")
    if is_single_zip:
        raw_zip = await files[0].read()
        if len(raw_zip) > max_total_bytes:
            raise HTTPException(
                status_code=413,
                detail="Uploaded .zip archive exceeds maximum allowed repository size",
            )
        validated_entries = _extract_zip_entries(raw_zip, max_total_bytes)
    else:
        total_bytes = 0
        for idx, upload_file in enumerate(files):
            raw_rel = (
                rel_paths[idx]
                if idx < len(rel_paths) and rel_paths[idx]
                else (upload_file.filename or "")
            )
            sanitized = _sanitize_upload_relative_path(raw_rel)
            data = await upload_file.read()
            if sanitized is None:
                continue
            total_bytes += len(data)
            if total_bytes > max_total_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Uploaded folder exceeds maximum allowed repository size",
                )
            validated_entries.append((sanitized, data))

    if not validated_entries:
        raise HTTPException(
            status_code=400,
            detail="No valid project files were found in the upload",
        )

    validated_entries = _strip_common_top_level_dir(validated_entries)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)

    try:
        await asyncio.to_thread(remove_tree_safely, gt_dir)
        baseline_sha = await asyncio.to_thread(
            _write_staged_upload_and_commit, repo_dir, validated_entries
        )
    except GitOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    reconciled_mem = await asyncio.to_thread(
        reconcile_workspace_memory_with_repo,
        stage_dir,
        repo_dir,
        repo_replaced=True,
    )
    await asyncio.to_thread(clear_agent_history, stage_dir)
    await _mirror_organizer_memory(repo, assessment_id, reconciled_mem)
    await _mirror_organizer_history(repo, assessment_id, [])

    assessment.staged_ready = True
    assessment.scenario_injected = False
    await repo.save_assessment(assessment)

    return {
        "staged_ready": True,
        "scenario_injected": False,
        "file_count": len(validated_entries),
        "baseline_commit_sha": baseline_sha,
        "tree": _build_file_tree(repo_dir, repo_dir),
    }


@router.delete("/stage")
async def clear_staged_workspace(assessment_id: str, request: Request) -> dict[str, object]:
    """Remove an assessment's staged baseline & ground-truth folder and reset readiness flags."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)

    # Preserve organizer pinned decisions & guardrails across stage clears
    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)
    reconciled_mem = await asyncio.to_thread(
        reconcile_workspace_memory_with_repo,
        stage_dir,
        repo_dir,
        repo_replaced=True,
    )
    await asyncio.to_thread(remove_tree_safely, stage_dir)

    has_custom_rules = bool(reconciled_mem.pinned_decisions) or (
        reconciled_mem.guardrails != WorkspaceGuardrails()
    )
    if has_custom_rules:
        await asyncio.to_thread(save_workspace_memory, stage_dir, reconciled_mem)

    await _mirror_organizer_memory(repo, assessment_id, reconciled_mem)
    await _mirror_organizer_history(repo, assessment_id, [])

    assessment.staged_ready = False
    assessment.scenario_injected = False
    await repo.save_assessment(assessment)

    return {
        "cleared": True,
        "assessment_id": assessment_id,
        "staged_ready": False,
        "scenario_injected": False,
        "tree": [],
    }


@router.get("/workspace/files")
async def list_staged_workspace_files(assessment_id: str, request: Request) -> dict[str, object]:
    """Return recursive VS Code file tree of the Organizer's staged repository."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo_dir = staged_repo_dir(settings, assessment_id)

    if not repo_dir.is_dir():
        return {
            "tree": [],
            "staged_ready": False,
            "scenario_injected": False,
        }

    return {
        "tree": _build_file_tree(repo_dir, repo_dir),
        "staged_ready": assessment.staged_ready,
        "scenario_injected": assessment.scenario_injected,
    }


@router.get("/workspace/files/content")
async def read_staged_workspace_file(
    assessment_id: str,
    request: Request,
    path: str = Query(..., min_length=1),
) -> dict[str, object]:
    """Read a single file from the Organizer's staged repository."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo_dir = staged_repo_dir(settings, assessment_id)
    if not repo_dir.is_dir():
        raise HTTPException(status_code=404, detail="Staged workspace has not been initialized")

    target = _resolve_staged_path(repo_dir, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {path}")

    content = target.read_text(encoding="utf-8", errors="replace")
    rel = target.relative_to(repo_dir.resolve()).as_posix()
    return {"path": rel, "content": content}


@router.put("/workspace/files/content")
async def write_staged_workspace_file(
    assessment_id: str,
    payload: StagedFileWriteRequest,
    request: Request,
) -> dict[str, object]:
    """Create or update a file inside the Organizer's staged repository."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)

    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)

    if not repo_dir.is_dir():
        repo_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(initialize_clean_baseline, repo_dir)

    root = repo_dir.resolve()
    target = _resolve_staged_path(repo_dir, payload.path)
    if target == root:
        raise HTTPException(status_code=403, detail="Cannot overwrite workspace root directory")
    if target.is_dir():
        raise HTTPException(status_code=409, detail=f"A directory exists at path: {payload.path}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload.content, encoding="utf-8")
    rel = target.relative_to(root).as_posix()

    if not assessment.scenario_injected:
        if not (repo_dir / ".git").is_dir():
            await asyncio.to_thread(initialize_clean_baseline, repo_dir)
        elif await asyncio.to_thread(has_uncommitted_changes, repo_dir):
            await asyncio.to_thread(commit_checkpoint, repo_dir, "baseline-clean")

    if not assessment.staged_ready:
        assessment.staged_ready = True
        await repo.save_assessment(assessment)

    reconciled_mem = await asyncio.to_thread(
        reconcile_workspace_memory_with_repo,
        stage_dir,
        repo_dir,
        edited_file=rel,
    )
    await _mirror_organizer_memory(repo, assessment_id, reconciled_mem)

    return {"path": rel, "content": payload.content}


@router.post("/workspace/files/folder", status_code=201)
async def create_staged_workspace_folder(
    assessment_id: str,
    payload: StagedFolderCreateRequest,
    request: Request,
) -> dict[str, object]:
    """Create a folder inside the Organizer's staged repository."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    repo_dir = staged_repo_dir(settings, assessment_id)

    if not repo_dir.is_dir():
        repo_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(initialize_clean_baseline, repo_dir)
        if not assessment.staged_ready:
            assessment.staged_ready = True
            await repo.save_assessment(assessment)

    root = repo_dir.resolve()
    target = _resolve_staged_path(repo_dir, payload.path)
    if target == root:
        raise HTTPException(status_code=403, detail="Cannot create workspace root directory")
    if target.exists() and target.is_file():
        raise HTTPException(status_code=409, detail=f"A file already exists at path: {payload.path}")

    target.mkdir(parents=True, exist_ok=True)
    rel = target.relative_to(root).as_posix()
    return {"path": rel, "created": True}


@router.delete("/workspace/files/content")
async def delete_staged_workspace_file(
    assessment_id: str,
    request: Request,
    path: str = Query(..., min_length=1),
) -> dict[str, object]:
    """Delete a file or folder inside the Organizer's staged repository."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    if not repo_dir.is_dir():
        raise HTTPException(status_code=404, detail="Staged workspace has not been initialized")

    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)

    root = repo_dir.resolve()
    target = _resolve_staged_path(repo_dir, path)
    if target == root:
        raise HTTPException(status_code=403, detail="Cannot delete workspace root directory")
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {path}")

    rel = target.relative_to(root).as_posix()
    if target.is_dir():
        remove_tree_safely(target)
    else:
        target.unlink()

    if (
        not assessment.scenario_injected
        and (repo_dir / ".git").is_dir()
        and await asyncio.to_thread(has_uncommitted_changes, repo_dir)
    ):
        await asyncio.to_thread(commit_checkpoint, repo_dir, "baseline-clean")

    reconciled_mem = await asyncio.to_thread(
        reconcile_workspace_memory_with_repo,
        stage_dir,
        repo_dir,
        deleted_path=rel,
    )
    await _mirror_organizer_memory(repo, assessment_id, reconciled_mem)

    return {"path": rel, "deleted": True}


def _run_staged_injection(
    *,
    assessment: AssessmentConfig,
    repo_dir: Path,
    gt_dir: Path,
    settings: Settings,
    instructions: str,
) -> tuple[str, str, list[str], GroundTruthIncident]:
    """Synchronously reset to clean baseline (if re-injecting) and run Scenario & Defect Injection."""
    if assessment.scenario_injected:
        reset_to_baseline_commit(repo_dir, message="baseline-clean")
    elif not (repo_dir / ".git").is_dir():
        initialize_clean_baseline(repo_dir)
    elif has_uncommitted_changes(repo_dir):
        commit_checkpoint(repo_dir, message="baseline-clean")

    remove_tree_safely(gt_dir)

    # Point plane_a_root at `<plane_a_root>/assessments` so inject_incident writes
    # strictly to `<plane_a_root>/assessments/<assessment_id>/ground_truth` (outside repo/).
    staged_settings = settings.model_copy(
        update={"plane_a_root": (settings.plane_a_root / "assessments").resolve()}
    )

    inject_kwargs: dict[str, object] = {
        "session_id": assessment.assessment_id,
        "role_track": assessment.role_track,
        "workspace_repo_dir": repo_dir,
        "settings": staged_settings,
    }
    inject_params = inspect.signature(inject_incident).parameters
    if "task_type" in inject_params:
        inject_kwargs["task_type"] = assessment.task_type
    if "custom_instructions" in inject_params:
        inject_kwargs["custom_instructions"] = instructions

    provisioned = inject_incident(**inject_kwargs)  # type: ignore[arg-type]
    incident_diff, files_changed = get_commit_diff(repo_dir, base_ref="HEAD~1", head_ref="HEAD")
    return (
        provisioned.incident_commit_sha,
        incident_diff,
        files_changed,
        provisioned.ground_truth,
    )


@router.post("/stage/inject")
async def inject_staged_scenario(
    assessment_id: str,
    request: Request,
    payload: Annotated[StageInjectRequest | None, Body()] = None,
) -> dict[str, object]:
    """Run the Scenario & Defect Injection Agent against the Organizer's staged repo."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)
    if not repo_dir.is_dir():
        raise HTTPException(
            status_code=400,
            detail="Staged workspace does not exist yet. Initialize or upload a project first.",
        )

    override_instructions = (payload.injection_instructions if payload else "").strip()
    instructions = (
        override_instructions
        or assessment.problem_statement_md.strip()
        or assessment.custom_instructions.strip()
    )

    try:
        incident_sha, incident_diff, files_changed, ground_truth = await asyncio.to_thread(
            _run_staged_injection,
            assessment=assessment,
            repo_dir=repo_dir,
            gt_dir=gt_dir,
            settings=settings,
            instructions=instructions,
        )
    except SyntaxGuardError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Injected scenario failed syntax verification: {exc}",
        ) from exc
    except GitOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    assessment.staged_ready = True
    assessment.scenario_injected = True
    await repo.save_assessment(assessment)

    dossier = await asyncio.to_thread(
        load_or_build_assessment_dossier,
        assessment,
        repo_dir,
        gt_dir,
        incident_diff=incident_diff,
        files_changed=files_changed,
    )
    if dossier is not None:
        dossier = await asyncio.to_thread(save_assessment_dossier, gt_dir, dossier)

    logger.info(
        "Staged scenario injected for assessment=%s commit=%s files=%d",
        assessment_id,
        incident_sha[:8],
        len(files_changed),
    )

    return {
        "scenario_injected": True,
        "incident_commit_sha": incident_sha,
        "incident_diff": incident_diff,
        "files_changed": files_changed,
        "ground_truth": ground_truth.model_dump(mode="json"),
        "incident_ticket": ground_truth.incident_ticket.model_dump(mode="json"),
        "dossier": dossier.model_dump(mode="json") if dossier else None,
    }


@router.get("/stage/preview")
async def get_staged_preview(assessment_id: str, request: Request) -> dict[str, object]:
    """Return the current Organizer staged snapshot, diff, ground truth, ticket, and dossier."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)

    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    repo_exists = repo_dir.is_dir()
    ground_truth = _load_staged_ground_truth(gt_dir) if gt_dir.is_dir() else None
    injected = bool(assessment.scenario_injected and repo_exists and ground_truth is not None)

    incident_diff = ""
    files_changed: list[str] = []
    if injected and (repo_dir / ".git").is_dir():
        incident_diff, files_changed = await asyncio.to_thread(
            get_commit_diff, repo_dir, "HEAD~1", "HEAD"
        )

    dossier = await asyncio.to_thread(
        load_or_build_assessment_dossier,
        assessment,
        repo_dir,
        gt_dir,
        incident_diff=incident_diff,
        files_changed=files_changed,
    )

    return {
        "staged_ready": bool(assessment.staged_ready and repo_exists),
        "scenario_injected": injected,
        "incident_diff": incident_diff,
        "files_changed": files_changed,
        "ground_truth": ground_truth.model_dump(mode="json") if ground_truth else None,
        "incident_ticket": (
            ground_truth.incident_ticket.model_dump(mode="json") if ground_truth else None
        ),
        "dossier": dossier.model_dump(mode="json") if dossier else None,
    }


@router.get("/agent/history")
async def get_workspace_agent_history(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Return persisted Organizer Workspace Agent chat & cited step history."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    messages = await _hydrate_organizer_history(repo, assessment_id, stage_dir)
    return {"messages": [m.model_dump(mode="json") for m in messages]}


@router.delete("/agent/history")
async def delete_workspace_agent_history(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Clear persisted Organizer Workspace Agent conversation history."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    await asyncio.to_thread(clear_agent_history, stage_dir)
    await _mirror_organizer_history(repo, assessment_id, [])
    return {"cleared": True}


@router.get("/agent/memory")
async def get_workspace_agent_memory(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Return Plane A Workspace Agent memory, active files, pinned decisions, guardrails & metrics."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    memory = await _hydrate_organizer_memory(repo, assessment_id, stage_dir)
    history = await _hydrate_organizer_history(repo, assessment_id, stage_dir)
    metrics = await asyncio.to_thread(
        compute_workspace_context_metrics,
        stage_dir,
        repo_dir,
        history,
        memory,
    )
    return {
        "memory": memory.model_dump(mode="json"),
        "metrics": metrics.model_dump(mode="json"),
    }


@router.put("/agent/memory")
async def put_workspace_agent_memory(
    assessment_id: str,
    payload: WorkspaceMemoryUpdateRequest,
    request: Request,
) -> dict[str, object]:
    """Update Plane A Organizer Workspace Agent rolling summary, decisions & guardrails."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)
    memory = await asyncio.to_thread(update_workspace_memory, stage_dir, payload)
    await _mirror_organizer_memory(repo, assessment_id, memory)
    history = await _hydrate_organizer_history(repo, assessment_id, stage_dir)
    metrics = await asyncio.to_thread(
        compute_workspace_context_metrics,
        stage_dir,
        repo_dir,
        history,
        memory,
    )
    return {
        "memory": memory.model_dump(mode="json"),
        "metrics": metrics.model_dump(mode="json"),
    }


@router.delete("/agent/memory")
async def delete_workspace_agent_memory(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Reset Plane A Organizer Workspace Agent memory & guardrails to defaults."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    memory = await asyncio.to_thread(reset_workspace_memory, stage_dir)
    await _mirror_organizer_memory(repo, assessment_id, memory)
    history = await _hydrate_organizer_history(repo, assessment_id, stage_dir)
    metrics = await asyncio.to_thread(
        compute_workspace_context_metrics,
        stage_dir,
        repo_dir,
        history,
        memory,
    )
    return {
        "reset": True,
        "memory": memory.model_dump(mode="json"),
        "metrics": metrics.model_dump(mode="json"),
    }


@router.post("/agent/cancel")
async def cancel_workspace_agent_run(
    assessment_id: str,
    request: Request,
    payload: Annotated[OrganizerAgentCancelRequest | None, Body()] = None,
) -> dict[str, object]:
    """Cooperatively stop an active Organizer Workspace Agent run."""
    await _get_assessment_or_404(assessment_id, request)
    run_id = payload.run_id if payload else None
    cancelled = run_cancellation_registry.cancel_run(assessment_id, run_id)
    return {"cancelled": cancelled, "assessment_id": assessment_id}


async def _prepare_workspace_agent_turn(
    assessment_id: str,
    request: Request,
) -> tuple[
    AssessmentConfig,
    Settings,
    SessionRepository,
    Path,
    Path,
    Path,
    str,
    str,
    str | None,
]:
    """Validate assessment, hydrate Plane A state, ensure staged repo exists, and load chaos_agent config."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    # Hydrate Plane A memory & history from Cloud Run repository if local disk is cold
    await _hydrate_organizer_memory(repo, assessment_id, stage_dir)
    await _hydrate_organizer_history(repo, assessment_id, stage_dir)

    # Auto-initialize empty workspace if needed so the Coding Agent can immediately build files
    if not repo_dir.is_dir():
        repo_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(initialize_clean_baseline, repo_dir)
        assessment.staged_ready = True
        await repo.save_assessment(assessment)

    # Pull Organizer's configured Workspace Coding/Scenario Agent instructions from Agent Studio
    chaos_cfg = None
    try:
        agents = await repo.list_agent_configs()
        chaos_cfg = next((a for a in agents if a.agent_id == "chaos_agent"), None)
    except Exception:  # noqa: BLE001
        chaos_cfg = None

    return (
        assessment,
        settings,
        repo,
        stage_dir,
        repo_dir,
        gt_dir,
        chaos_cfg.system_instructions if chaos_cfg else "",
        chaos_cfg.skill_markdown if chaos_cfg else "",
        chaos_cfg.model if chaos_cfg else None,
    )


async def _finalize_workspace_agent_turn(
    *,
    assessment: AssessmentConfig,
    repo: SessionRepository,
    stage_dir: Path,
    repo_dir: Path,
    result: OrganizerAgentChatResponse,
) -> dict[str, object]:
    """Persist assessment flags, mirror Plane A memory/history, and attach refreshed workspace tree."""
    assessment_dirty = False
    if result.staged_ready and not assessment.staged_ready:
        assessment.staged_ready = True
        assessment_dirty = True
    if not result.cancelled and result.scenario_injected and not assessment.scenario_injected:
        assessment.scenario_injected = True
        assessment_dirty = True
    if not result.cancelled and result.problem_statement_md and result.problem_statement_md.strip():
        assessment.problem_statement_md = result.problem_statement_md.strip()
        assessment_dirty = True
    if assessment_dirty:
        await repo.save_assessment(assessment)

    # Mirror updated memory & chat history to persistence repository for Cloud Run parity
    latest_memory = await asyncio.to_thread(load_workspace_memory, stage_dir)
    latest_history = await asyncio.to_thread(load_agent_history, stage_dir)
    await _mirror_organizer_memory(repo, assessment.assessment_id, latest_memory)
    await _mirror_organizer_history(repo, assessment.assessment_id, latest_history)

    tree = _build_file_tree(repo_dir, repo_dir) if repo_dir.is_dir() else []
    return {
        **result.model_dump(mode="json"),
        "tree": tree,
    }


@router.post("/agent/chat")
async def chat_with_workspace_agent(
    assessment_id: str,
    payload: OrganizerAgentChatRequest,
    request: Request,
) -> dict[str, object]:
    """Talk to or task the Organizer Workspace Agent (Chat/Plan or autonomous Coding Agent)."""
    (
        assessment,
        settings,
        repo,
        stage_dir,
        repo_dir,
        gt_dir,
        custom_instructions,
        custom_skill_md,
        default_agent_model,
    ) = await _prepare_workspace_agent_turn(assessment_id, request)

    run_id = (payload.run_id or "").strip() or new_uuid()
    cancel_event = run_cancellation_registry.register_run(assessment_id, run_id)

    async def _watch_client_disconnect() -> None:
        while not cancel_event.is_set():
            if await request.is_disconnected():
                cancel_event.set()
                return
            await asyncio.sleep(0.15)

    disconnect_watcher = asyncio.create_task(_watch_client_disconnect())
    try:
        result = await run_organizer_workspace_agent(
            assessment=assessment,
            assessment_stage_dir=stage_dir,
            repo_dir=repo_dir,
            ground_truth_dir=gt_dir,
            payload=payload,
            settings=settings,
            custom_agent_instructions=custom_instructions,
            custom_agent_skill_md=custom_skill_md,
            default_agent_model=default_agent_model,
            cancel_event=cancel_event,
        )
    finally:
        disconnect_watcher.cancel()
        with suppress(asyncio.CancelledError):
            await disconnect_watcher
        run_cancellation_registry.clear_run(assessment_id, run_id)

    return await _finalize_workspace_agent_turn(
        assessment=assessment,
        repo=repo,
        stage_dir=stage_dir,
        repo_dir=repo_dir,
        result=result,
    )


@router.post("/agent/chat/stream")
async def stream_chat_with_workspace_agent(
    assessment_id: str,
    payload: OrganizerAgentChatRequest,
    request: Request,
) -> StreamingResponse:
    """Stream Organizer Workspace Agent tool steps, Markdown deltas, and final result via SSE."""
    (
        assessment,
        settings,
        repo,
        stage_dir,
        repo_dir,
        gt_dir,
        custom_instructions,
        custom_skill_md,
        default_agent_model,
    ) = await _prepare_workspace_agent_turn(assessment_id, request)

    run_id = (payload.run_id or "").strip() or new_uuid()
    cancel_event = run_cancellation_registry.register_run(assessment_id, run_id)

    async def event_generator() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        loop_thread_id = threading.get_ident()
        queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()

        def _enqueue(event: dict[str, object] | None) -> None:
            if threading.get_ident() == loop_thread_id:
                queue.put_nowait(event)
            elif not loop.is_closed():
                with suppress(RuntimeError):
                    loop.call_soon_threadsafe(queue.put_nowait, event)

        def _on_step(step: AgentStepCitation) -> None:
            _enqueue({"type": "step", "step": step.model_dump(mode="json")})

        def _on_text_delta(text: str) -> None:
            if text:
                _enqueue({"type": "delta", "text": text})

        queue.put_nowait(
            {
                "type": "status",
                "message": (
                    "Inspecting staged workspace..."
                    if payload.mode == "agent"
                    else "Thinking..."
                ),
            }
        )

        async def _watch_client_disconnect() -> None:
            while not cancel_event.is_set():
                if await request.is_disconnected():
                    cancel_event.set()
                    return
                await asyncio.sleep(0.15)

        async def _run_agent() -> None:
            try:
                result = await run_organizer_workspace_agent(
                    assessment=assessment,
                    assessment_stage_dir=stage_dir,
                    repo_dir=repo_dir,
                    ground_truth_dir=gt_dir,
                    payload=payload,
                    settings=settings,
                    custom_agent_instructions=custom_instructions,
                    custom_agent_skill_md=custom_skill_md,
                    default_agent_model=default_agent_model,
                    cancel_event=cancel_event,
                    on_step=_on_step,
                    on_text_delta=_on_text_delta,
                )
                final_payload = await _finalize_workspace_agent_turn(
                    assessment=assessment,
                    repo=repo,
                    stage_dir=stage_dir,
                    repo_dir=repo_dir,
                    result=result,
                )
                # Yield once so any thread-scheduled step/delta callbacks enqueue before terminal event
                await asyncio.sleep(0)
                if result.cancelled:
                    queue.put_nowait({"type": "cancelled", "payload": final_payload})
                else:
                    queue.put_nowait({"type": "complete", "payload": final_payload})
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Streaming Organizer Workspace Agent failed (assessment=%s): %s",
                    assessment_id,
                    exc,
                )
                queue.put_nowait({"type": "error", "detail": str(exc)})
            finally:
                queue.put_nowait(None)

        disconnect_watcher = asyncio.create_task(_watch_client_disconnect())
        agent_task = asyncio.create_task(_run_agent())
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield f"data: {json.dumps(event)}\n\n"
            await agent_task
        finally:
            disconnect_watcher.cancel()
            with suppress(asyncio.CancelledError):
                await disconnect_watcher
            if not agent_task.done():
                cancel_event.set()
                agent_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await agent_task
            run_cancellation_registry.clear_run(assessment_id, run_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
