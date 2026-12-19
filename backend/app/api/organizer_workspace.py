"""Organizer Workspace Studio endpoints for Plane A repo staging, editing, upload, and defect injection."""

from __future__ import annotations

import asyncio
import inspect
import io
import stat
import zipfile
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
from app.middleware import resolve_jailed_path
from app.organizer_agent import (
    OrganizerAgentChatRequest,
    clear_agent_history,
    load_agent_history,
    run_organizer_workspace_agent,
)
from app.schemas.assessment import AssessmentConfig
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


@router.post("/stage/init")
async def init_staged_workspace(assessment_id: str, request: Request) -> dict[str, object]:
    """Initialize/clone an assessment repository into the Organizer's Plane A staged workspace."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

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

    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    try:
        await asyncio.to_thread(remove_tree_safely, gt_dir)
        baseline_sha = await asyncio.to_thread(
            _write_staged_upload_and_commit, repo_dir, validated_entries
        )
    except GitOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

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
    await asyncio.to_thread(remove_tree_safely, stage_dir)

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
    repo_dir = staged_repo_dir(settings, assessment_id)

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
    repo_dir = staged_repo_dir(settings, assessment_id)
    if not repo_dir.is_dir():
        raise HTTPException(status_code=404, detail="Staged workspace has not been initialized")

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
    }


@router.get("/stage/preview")
async def get_staged_preview(assessment_id: str, request: Request) -> dict[str, object]:
    """Return the current Organizer staged snapshot, diff, ground truth, and candidate ticket."""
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

    return {
        "staged_ready": bool(assessment.staged_ready and repo_exists),
        "scenario_injected": injected,
        "incident_diff": incident_diff,
        "files_changed": files_changed,
        "ground_truth": ground_truth.model_dump(mode="json") if ground_truth else None,
        "incident_ticket": (
            ground_truth.incident_ticket.model_dump(mode="json") if ground_truth else None
        ),
    }


@router.get("/agent/history")
async def get_workspace_agent_history(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Return persisted Organizer Workspace Agent chat & cited step history."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    messages = await asyncio.to_thread(load_agent_history, stage_dir)
    return {"messages": [m.model_dump(mode="json") for m in messages]}


@router.delete("/agent/history")
async def delete_workspace_agent_history(
    assessment_id: str,
    request: Request,
) -> dict[str, object]:
    """Clear persisted Organizer Workspace Agent conversation history."""
    await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    stage_dir = staged_assessment_dir(settings, assessment_id)
    await asyncio.to_thread(clear_agent_history, stage_dir)
    return {"cleared": True}


@router.post("/agent/chat")
async def chat_with_workspace_agent(
    assessment_id: str,
    payload: OrganizerAgentChatRequest,
    request: Request,
) -> dict[str, object]:
    """Talk to or task the Organizer Workspace Agent (Chat/Plan or autonomous Coding Agent)."""
    assessment = await _get_assessment_or_404(assessment_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    repo_dir = staged_repo_dir(settings, assessment_id)
    gt_dir = staged_ground_truth_dir(settings, assessment_id)

    # Auto-initialize empty workspace if needed so the Coding Agent can immediately build files
    if not repo_dir.is_dir():
        repo_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(initialize_clean_baseline, repo_dir)
        assessment.staged_ready = True
        await repo.save_assessment(assessment)

    # Pull Organizer's configured Scenario/Coding Agent instructions from Platform Agent Studio
    chaos_cfg = None
    try:
        agents = await repo.list_platform_agents()
        chaos_cfg = next((a for a in agents if a.agent_id == "chaos_agent"), None)
    except Exception:  # noqa: BLE001
        chaos_cfg = None

    result = await run_organizer_workspace_agent(
        assessment=assessment,
        assessment_stage_dir=stage_dir,
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        payload=payload,
        settings=settings,
        custom_agent_instructions=chaos_cfg.system_instructions if chaos_cfg else "",
        custom_agent_skill_md=chaos_cfg.skill_markdown if chaos_cfg else "",
        default_agent_model=chaos_cfg.model if chaos_cfg else None,
    )

    assessment_dirty = False
    if result.staged_ready and not assessment.staged_ready:
        assessment.staged_ready = True
        assessment_dirty = True
    if result.scenario_injected and not assessment.scenario_injected:
        assessment.scenario_injected = True
        assessment_dirty = True
    if result.problem_statement_md and result.problem_statement_md.strip():
        assessment.problem_statement_md = result.problem_statement_md.strip()
        assessment_dirty = True
    if assessment_dirty:
        await repo.save_assessment(assessment)

    tree = _build_file_tree(repo_dir, repo_dir) if repo_dir.is_dir() else []
    return {
        **result.model_dump(mode="json"),
        "tree": tree,
    }
