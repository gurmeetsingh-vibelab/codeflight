"""Thread-safe cooperative cancellation registry for Organizer Workspace Agent runs."""

from __future__ import annotations

import threading


class AgentRunCancelledError(RuntimeError):
    """Raised when an active Organizer Workspace Agent run is stopped by the organizer."""


class RunCancellationRegistry:
    """Thread-safe registry tracking active Organizer Workspace Agent runs per assessment."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runs: dict[str, dict[str, threading.Event]] = {}

    def register_run(self, assessment_id: str, run_id: str) -> threading.Event:
        """Register an active run and return its cooperative cancellation Event."""
        event = threading.Event()
        with self._lock:
            self._runs.setdefault(assessment_id, {})[run_id] = event
        return event

    def cancel_run(self, assessment_id: str, run_id: str | None = None) -> bool:
        """Signal cancellation for a specific run_id or all active runs of an assessment.

        Returns True if at least one active run was found and signalled.
        """
        cleaned_run_id = (run_id or "").strip() or None
        with self._lock:
            active = self._runs.get(assessment_id)
            if not active:
                return False
            if cleaned_run_id is not None:
                event = active.get(cleaned_run_id)
                if event is None:
                    return False
                event.set()
                return True
            for event in active.values():
                event.set()
            return True

    def clear_run(self, assessment_id: str, run_id: str) -> None:
        """Remove a completed or cancelled run from the registry."""
        with self._lock:
            active = self._runs.get(assessment_id)
            if not active:
                return
            active.pop(run_id, None)
            if not active:
                self._runs.pop(assessment_id, None)

    def is_cancelled(self, assessment_id: str, run_id: str) -> bool:
        """Return True if the specified active run has been marked cancelled."""
        with self._lock:
            event = self._runs.get(assessment_id, {}).get(run_id)
            return bool(event and event.is_set())


run_cancellation_registry = RunCancellationRegistry()
