"""POSIX OS-level sandboxing helpers for Cloud Run Gen2 Linux containers.

Enforces kernel-level Two-Plane isolation when the container runs on Linux/Cloud Run Gen2:
- Plane A (FastAPI control plane) owns `/var/bugforge/control` (`0700`) and `/app/backend` (`0700`).
- Plane B (candidate PTYs, Agent Flow test runs, and hidden test executions) drop privileges
  downward via `setgid`/`setuid` to the unprivileged `sandbox` user (`1001:1001`) with POSIX
  `RLIMIT_FSIZE`, `RLIMIT_NOFILE`, and `RLIMIT_NPROC` guards.

Because Cloud Run Gen2 disables privilege escalation (`no_new_privs`), the `sandbox` child
process can never escalate back up, cannot read `/var/bugforge/control/*` or `/proc/1/environ`,
and cannot enumerate `/var/bugforge/workspaces` (`0711`). On Windows or non-root local dev hosts,
these helpers gracefully degrade without breaking local workflows.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

SANDBOX_USERNAME = "sandbox"


def resolve_sandbox_identity() -> tuple[int, int] | None:
    """Return `(uid, gid)` for the unprivileged `sandbox` user when running as root on POSIX."""
    if os.name != "posix":
        return None
    geteuid = getattr(os, "geteuid", None)
    if not callable(geteuid) or geteuid() != 0:
        return None
    try:
        import pwd  # POSIX only

        pw = pwd.getpwnam(SANDBOX_USERNAME)
        return pw.pw_uid, pw.pw_gid
    except (ImportError, KeyError):
        return None


def prepare_sandbox_dir(target_dir: Path, *, mode: int = 0o700) -> None:
    """Recursively hand ownership of a Plane B session or staging directory to `sandbox`."""
    identity = resolve_sandbox_identity()
    if identity is None or not target_dir.exists():
        return
    uid, gid = identity
    try:
        os.chown(target_dir, uid, gid)
        os.chmod(target_dir, mode)
    except OSError:
        return
    for root, dirs, files in os.walk(target_dir, followlinks=False):
        root_path = Path(root)
        for name in dirs:
            p = root_path / name
            if not p.is_symlink():
                try:
                    os.chown(p, uid, gid)
                except OSError:
                    pass
        for name in files:
            p = root_path / name
            if not p.is_symlink():
                try:
                    os.chown(p, uid, gid)
                except OSError:
                    pass


def make_sandbox_preexec_fn(
    *,
    max_fsize_mb: int = 64,
    max_nofile: int = 512,
    max_nproc: int = 128,
) -> Callable[[], None] | None:
    """Return a POSIX `preexec_fn` applying safe resource limits against fork bombs & disk fills."""
    if os.name != "posix":
        return None

    def _apply_limits() -> None:
        try:
            import resource  # POSIX only
        except ImportError:
            return

        limits: list[tuple[int, int]] = [
            (resource.RLIMIT_FSIZE, max_fsize_mb * 1024 * 1024),
            (resource.RLIMIT_NOFILE, max_nofile),
        ]
        if hasattr(resource, "RLIMIT_NPROC"):
            limits.append((resource.RLIMIT_NPROC, max_nproc))

        for res_id, desired in limits:
            try:
                soft, hard = resource.getrlimit(res_id)
                capped_hard = desired if hard == resource.RLIM_INFINITY else min(hard, desired)
                capped_soft = desired if soft == resource.RLIM_INFINITY else min(soft, capped_hard)
                resource.setrlimit(res_id, (capped_soft, capped_hard))
            except (OSError, ValueError):
                pass

    return _apply_limits


def posix_subprocess_sandbox_kwargs(
    *,
    max_fsize_mb: int = 64,
    max_nofile: int = 512,
    max_nproc: int = 128,
) -> dict[str, Any]:
    """Build safe POSIX subprocess kwargs (`user`, `group`, `extra_groups`, `preexec_fn`)."""
    if os.name != "posix":
        return {}
    kwargs: dict[str, Any] = {}
    identity = resolve_sandbox_identity()
    if identity is not None:
        uid, gid = identity
        kwargs["user"] = uid
        kwargs["group"] = gid
        kwargs["extra_groups"] = []
    preexec = make_sandbox_preexec_fn(
        max_fsize_mb=max_fsize_mb,
        max_nofile=max_nofile,
        max_nproc=max_nproc,
    )
    if preexec is not None:
        kwargs["preexec_fn"] = preexec
    return kwargs
