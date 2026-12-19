"""Safe local dev launcher for BugForge backend (watches ONLY backend/app, never data/)."""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8081"))
    app_dir = str((Path(__file__).resolve().parent / "app"))
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=port,
        reload=True,
        reload_dirs=[app_dir],
    )
