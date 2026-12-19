"""Resilient PTY + tmux terminal manager with scrollback replay and scrubbed env.

- POSIX (Linux / Cloud Run): spawns a real PTY attached to a persistent `tmux` session.
- Windows (Local Dev): uses threaded `subprocess.Popen` (works reliably on every asyncio
  event loop without Proactor/Selector NotImplementedError).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import os
import shutil
import subprocess
import threading
from pathlib import Path

from app.logging_utils import get_logger
from app.terminal.env_scrubber import build_scrubbed_pty_env
from app.terminal.sandbox_posix import (
    make_sandbox_preexec_fn,
    posix_subprocess_sandbox_kwargs,
    prepare_sandbox_dir,
    resolve_sandbox_identity,
)

logger = get_logger("terminal.pty_manager", plane="PLANE_B")

_WIN_PROMPT_START = "__BF_CWD__"
_WIN_PROMPT_END = "__BF_END__"


def _enqueue_bounded(queue: asyncio.Queue[str | None], item: str | None) -> None:
    """Push item into a bounded asyncio.Queue, dropping oldest entry if full."""
    if queue.full():
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
    with contextlib.suppress(asyncio.QueueFull):
        queue.put_nowait(item)


class SessionTerminal:
    """Manages one candidate session's interactive shell with scrollback replay."""

    def __init__(
        self,
        session_id: str,
        workspace_repo: Path,
        api_base_url: str | None = None,
        candidate_api_key: str | None = None,
        sandboxed: bool = True,
    ) -> None:
        self.session_id = session_id
        self.workspace_repo = workspace_repo.resolve()
        self.api_base_url = api_base_url
        self.candidate_api_key = candidate_api_key
        self.sandboxed = sandboxed
        self._scrollback: collections.deque[str] = collections.deque(maxlen=400)
        self._posix_proc: subprocess.Popen[bytes] | None = None
        self._win_proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._use_posix_pty = os.name == "posix"
        self.needs_local_echo = not self._use_posix_pty
        self._lock = asyncio.Lock()

        # Single-reader pub/sub state (prevents orphaned os.read threads on WS reconnect)
        self._sub_lock = threading.Lock()
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str | None]]] = set()
        self._default_queue: asyncio.Queue[str | None] | None = None
        self._default_queue_loop: asyncio.AbstractEventLoop | None = None
        self._reader_thread: threading.Thread | None = None
        self._closed = False
        self._banner_seeded = False

        # Windows dynamic relative-CWD prompt state
        self.current_rel_cwd: str = "."
        self.current_prompt: str = "codeflight> "
        self._prompt_carry: str = ""
        self._seen_first_chunk: bool = False

    def seed_banner_once(self, banner: str) -> None:
        """Record the initial workspace banner once into scrollback."""
        if not banner:
            return
        with self._sub_lock:
            if not self._banner_seeded:
                self._banner_seeded = True
                self._scrollback.append(banner)

    def record_local_echo(self, text: str) -> None:
        """Record locally echoed user commands in scrollback for clean refresh replay."""
        if not text:
            return
        with self._sub_lock:
            self._scrollback.append(text)

    def attach_subscriber(self) -> tuple[str, asyncio.Queue[str | None]]:
        """Atomically snapshot scrollback replay and subscribe to live terminal output."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=500)
        with self._sub_lock:
            replay = "".join(self._scrollback)
            self._subscribers.add((loop, queue))
        return replay, queue

    def detach_subscriber(self, queue: asyncio.Queue[str | None]) -> None:
        """Remove a WebSocket subscriber queue on disconnect."""
        with self._sub_lock:
            self._subscribers = {
                (loop, q) for (loop, q) in self._subscribers if q is not queue
            }

    def _format_win_prompt(self, raw_cwd: str) -> str:
        """Convert Windows cmd.exe full CWD into a safe workspace-relative prompt."""
        try:
            cwd_path = Path(raw_cwd.strip()).resolve()
            root_path = self.workspace_repo.resolve()
            if cwd_path == root_path:
                self.current_rel_cwd = "."
                self.current_prompt = "codeflight> "
            elif cwd_path.is_relative_to(root_path):
                rel = cwd_path.relative_to(root_path).as_posix()
                self.current_rel_cwd = rel
                self.current_prompt = f"codeflight/{rel}> "
            else:
                leaf = cwd_path.name or ".."
                self.current_rel_cwd = f"../{leaf}"
                self.current_prompt = f"codeflight (../{leaf})> "
        except (OSError, ValueError):
            self.current_rel_cwd = "."
            self.current_prompt = "codeflight> "
        return self.current_prompt

    def _transform_win_output(self, chunk: str) -> str:
        """Rewrite Windows sentinel prompts into relative workspace prompts across chunk boundaries."""
        text = self._prompt_carry + chunk
        self._prompt_carry = ""

        out_parts: list[str] = []
        cursor = 0
        while True:
            start_idx = text.find(_WIN_PROMPT_START, cursor)
            if start_idx == -1:
                tail = text[cursor:]
                # Hold back any partial prefix of _WIN_PROMPT_START split across reads
                max_prefix = min(len(tail), len(_WIN_PROMPT_START) - 1)
                held = 0
                for k in range(max_prefix, 0, -1):
                    if tail.endswith(_WIN_PROMPT_START[:k]):
                        held = k
                        break
                if held:
                    out_parts.append(tail[:-held])
                    self._prompt_carry = tail[-held:]
                else:
                    out_parts.append(tail)
                break

            out_parts.append(text[cursor:start_idx])
            end_idx = text.find(_WIN_PROMPT_END, start_idx + len(_WIN_PROMPT_START))
            if end_idx == -1:
                self._prompt_carry = text[start_idx:]
                break

            raw_cwd = text[start_idx + len(_WIN_PROMPT_START) : end_idx]
            out_parts.append(self._format_win_prompt(raw_cwd))
            cursor = end_idx + len(_WIN_PROMPT_END)

        result = "".join(out_parts)
        if not self._seen_first_chunk and result:
            self._seen_first_chunk = True
            if result == f"\r\n{self.current_prompt}":
                result = self.current_prompt
        return result

    def _publish_chunk(self, text: str | None) -> None:
        with self._sub_lock:
            if text:
                self._scrollback.append(text)
            targets: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str | None]]] = list(
                self._subscribers
            )
            if self._default_queue is not None and self._default_queue_loop is not None:
                targets.append((self._default_queue_loop, self._default_queue))

        for loop, queue in targets:
            if not loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(_enqueue_bounded, queue, text)

    def _reader_loop(self, fd: int) -> None:
        """Single background reader thread draining PTY/pipe stdout to scrollback & subscribers."""
        try:
            while not self._closed:
                try:
                    data = os.read(fd, 4096)
                except (OSError, ValueError):
                    break
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
                if not self._use_posix_pty:
                    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
                    text = self._transform_win_output(text)
                if text:
                    self._publish_chunk(text)
        finally:
            self._publish_chunk(None)

    def _ensure_default_queue(self) -> asyncio.Queue[str | None]:
        loop = asyncio.get_running_loop()
        with self._sub_lock:
            if self._default_queue is None or self._default_queue_loop is not loop:
                self._default_queue = asyncio.Queue(maxsize=500)
                self._default_queue_loop = loop
            return self._default_queue

    async def ensure_started(self) -> None:
        """Start or reattach to the session shell."""
        async with self._lock:
            self._ensure_default_queue()
            if self._use_posix_pty and self._master_fd is not None and self._posix_proc is not None and self._posix_proc.poll() is None:
                return
            if not self._use_posix_pty and self._win_proc is not None and self._win_proc.poll() is None:
                return

            self._closed = False
            self._prompt_carry = ""
            self._seen_first_chunk = False
            self.workspace_repo.mkdir(parents=True, exist_ok=True)

            env = build_scrubbed_pty_env(
                self.workspace_repo,
                self.session_id,
                api_base_url=self.api_base_url,
                candidate_api_key=self.candidate_api_key,
            )

            read_fd: int
            if self._use_posix_pty:
                import fcntl  # POSIX only
                import pty  # POSIX only
                import tempfile
                import termios  # POSIX only

                tmux_session = f"bf_{self.session_id.replace('-', '')[:16]}"
                tmux_tmp = Path(tempfile.gettempdir()) / f"bf_tmux_{tmux_session}"
                tmux_tmp.mkdir(parents=True, exist_ok=True)
                env["TMUX_TMPDIR"] = str(tmux_tmp)
                env["PS1"] = "studio:\\W$ " if not self.sandboxed else "codeflight:\\W$ "

                identity = resolve_sandbox_identity() if self.sandboxed else None
                if identity is not None:
                    prepare_sandbox_dir(self.workspace_repo.parent, mode=0o700)
                    prepare_sandbox_dir(tmux_tmp, mode=0o700)

                master_fd, slave_fd = pty.openpty()
                if identity is not None:
                    uid, gid = identity
                    with contextlib.suppress(OSError):
                        slave_name = os.ttyname(slave_fd)
                        os.chown(slave_name, uid, gid)
                        os.chmod(slave_name, 0o600)

                tmux_bin = shutil.which("tmux")
                # Dedicated per-session tmux server (-L) + no user config (-f /dev/null)
                # prevents cross-session env/socket leakage between concurrent candidates.
                cmd = (
                    [tmux_bin, "-L", tmux_session, "-f", "/dev/null", "new-session", "-A", "-s", tmux_session]
                    if tmux_bin
                    else ["/bin/bash", "--noprofile", "--norc", "-i"]
                )
                rlimit_fn = make_sandbox_preexec_fn() if self.sandboxed else None

                def _pty_preexec() -> None:
                    os.setsid()
                    with contextlib.suppress(OSError):
                        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
                    if rlimit_fn is not None:
                        rlimit_fn()

                popen_kwargs: dict[str, object] = {
                    "stdin": slave_fd,
                    "stdout": slave_fd,
                    "stderr": slave_fd,
                    "cwd": str(self.workspace_repo),
                    "env": env,
                    "close_fds": True,
                    "preexec_fn": _pty_preexec,
                }
                if identity is not None:
                    uid, gid = identity
                    popen_kwargs["user"] = uid
                    popen_kwargs["group"] = gid
                    popen_kwargs["extra_groups"] = []

                self._tmux_socket = tmux_session if tmux_bin else None
                self._tmux_tmp_dir = tmux_tmp

                def _spawn_posix() -> subprocess.Popen[bytes]:
                    return subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]

                try:
                    # Use stdlib subprocess.Popen via to_thread (uvloop rejects user/group kwargs)
                    self._posix_proc = await asyncio.to_thread(_spawn_posix)
                except Exception:
                    with contextlib.suppress(OSError):
                        os.close(master_fd)
                    raise
                finally:
                    with contextlib.suppress(OSError):
                        os.close(slave_fd)

                self._master_fd = master_fd
                read_fd = master_fd
            else:
                shell_bin = shutil.which("cmd.exe") or "cmd.exe"
                prompt_cmd = f"prompt {_WIN_PROMPT_START}$P{_WIN_PROMPT_END}"

                def _spawn_win() -> subprocess.Popen[bytes]:
                    return subprocess.Popen(
                        [shell_bin, "/D", "/Q", "/K", prompt_cmd],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        cwd=str(self.workspace_repo),
                        env=env,
                        bufsize=0,
                    )

                self._win_proc = await asyncio.to_thread(_spawn_win)
                assert self._win_proc.stdout is not None
                read_fd = self._win_proc.stdout.fileno()

            self._reader_thread = threading.Thread(
                target=self._reader_loop,
                args=(read_fd,),
                name=f"bf-term-{self.session_id[:8]}",
                daemon=True,
            )
            self._reader_thread.start()
            logger.info("Started Plane B terminal", extra={"session_id": self.session_id})

    def get_replay_buffer(self) -> str:
        """Return buffered terminal output for instant replay after browser refresh."""
        with self._sub_lock:
            return "".join(self._scrollback)

    async def write_input(self, data: str) -> None:
        """Send raw keystrokes/commands to the terminal."""
        await self.ensure_started()
        if self._use_posix_pty and self._master_fd is not None:
            raw = data.encode("utf-8", errors="replace")
            await asyncio.to_thread(os.write, self._master_fd, raw)
        elif self._win_proc and self._win_proc.stdin:
            # Normalize Enter (\r -> \r\n) for Windows cmd.exe pipe stdin
            normalized = data.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
            raw = normalized.encode("utf-8", errors="replace")

            def _write_win() -> None:
                assert self._win_proc and self._win_proc.stdin
                self._win_proc.stdin.write(raw)
                self._win_proc.stdin.flush()

            await asyncio.to_thread(_write_win)

    async def read_chunk(self) -> str:
        """Read next output chunk from the terminal (cancellable without leaking reader threads)."""
        await self.ensure_started()
        queue = self._ensure_default_queue()
        item = await queue.get()
        return "" if item is None else item

    def resize(self, cols: int, rows: int) -> None:
        """Resize POSIX PTY window dimensions."""
        if self._use_posix_pty and self._master_fd is not None:
            import fcntl
            import struct
            import termios

            winsize = struct.pack("HHHH", max(rows, 5), max(cols, 20), 0, 0)
            fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, winsize)

    async def close(self) -> None:
        self._closed = True
        if self._master_fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._master_fd)
            self._master_fd = None
        if self._posix_proc is not None:
            if self._posix_proc.poll() is None:
                with contextlib.suppress(OSError):
                    self._posix_proc.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    await asyncio.to_thread(self._posix_proc.wait, 2)
            self._posix_proc = None
        tmux_socket = getattr(self, "_tmux_socket", None)
        tmux_tmp_dir = getattr(self, "_tmux_tmp_dir", None)
        if self._use_posix_pty and tmux_socket:
            tmux_bin = shutil.which("tmux")
            if tmux_bin:
                kill_env = {"PATH": os.environ.get("PATH", "")}
                if tmux_tmp_dir is not None:
                    kill_env["TMUX_TMPDIR"] = str(tmux_tmp_dir)
                sandbox_kwargs = posix_subprocess_sandbox_kwargs() if self.sandboxed else {}
                sandbox_kwargs.pop("preexec_fn", None)
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    await asyncio.to_thread(
                        subprocess.run,
                        [tmux_bin, "-L", tmux_socket, "kill-server"],
                        env=kill_env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=3,
                        check=False,
                        **sandbox_kwargs,
                    )
            if tmux_tmp_dir is not None:
                with contextlib.suppress(OSError):
                    shutil.rmtree(tmux_tmp_dir, ignore_errors=True)
            self._tmux_socket = None
        if self._win_proc is not None:
            if self._win_proc.poll() is None:
                with contextlib.suppress(OSError):
                    self._win_proc.terminate()
            if self._win_proc.stdin:
                with contextlib.suppress(OSError):
                    self._win_proc.stdin.close()
            if self._win_proc.stdout:
                with contextlib.suppress(OSError):
                    self._win_proc.stdout.close()
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                await asyncio.to_thread(self._win_proc.wait, 2)
            self._win_proc = None
        self._publish_chunk(None)


class TerminalRegistry:
    """Maps active session_id -> SessionTerminal so reconnects reattach cleanly."""

    def __init__(self) -> None:
        self._terminals: dict[str, SessionTerminal] = {}

    def get_or_create(
        self,
        session_id: str,
        workspace_repo: Path,
        api_base_url: str | None = None,
        candidate_api_key: str | None = None,
        sandboxed: bool = True,
    ) -> SessionTerminal:
        if session_id not in self._terminals:
            self._terminals[session_id] = SessionTerminal(
                session_id,
                workspace_repo,
                api_base_url=api_base_url,
                candidate_api_key=candidate_api_key,
                sandboxed=sandboxed,
            )
        return self._terminals[session_id]

    async def close_all(self) -> None:
        for term in list(self._terminals.values()):
            await term.close()
        self._terminals.clear()
