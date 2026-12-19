"""Tests verifying unified Cloud Run SPA serving, path safety, and deployment artifacts."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_unified_spa_serving_and_reserved_paths(tmp_path: Path) -> None:
    """Unified Cloud Run mode serves React SPA cleanly without leaking files or hijacking /api."""
    dist_dir = tmp_path / "frontend_dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>CodeFlight SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    # Secret file sitting outside frontend_dist to test traversal protection
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP_SECRET_PLANE_A", encoding="utf-8")

    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "control" / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=Path("./templates"),
        frontend_dist_dir=dist_dir,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        # Root & deep client routes serve SPA index.html
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "CodeFlight SPA" in root_res.text

        organizer_res = client.get("/organizer/assessments")
        assert organizer_res.status_code == 200
        assert "CodeFlight SPA" in organizer_res.text

        # Static asset is served directly
        js_res = client.get("/assets/app.js")
        assert js_res.status_code == 200
        assert "console.log" in js_res.text

        # /ready probe still hits FastAPI and confirms Two-Plane isolation
        ready_res = client.get("/ready")
        assert ready_res.status_code == 200
        assert ready_res.json()["status"] == "ready"
        assert ready_res.json()["planes_isolated"] is True

        # Unknown /api/* path must return 404 JSON, never index.html
        api_404 = client.get("/api/v1/does-not-exist")
        assert api_404.status_code == 404
        assert "CodeFlight SPA" not in api_404.text

        # Path traversal attempt must never leak files outside frontend_dist
        traversal = client.get("/..%2Fsecret.txt")
        assert "TOP_SECRET_PLANE_A" not in traversal.text


def test_cloudrun_deployment_files_present_and_hardened() -> None:
    """Verify Cloud Run deployment configs exist and avoid known production misconfigurations."""
    repo_root = Path(__file__).resolve().parents[2]
    assert (repo_root / ".dockerignore").is_file()
    assert (repo_root / "deploy" / "Dockerfile.cloudrun").is_file()
    assert (repo_root / "deploy" / "cloudbuild.yaml").is_file()
    assert (repo_root / "deploy" / "cloudrun-deploy.ps1").is_file()
    assert (repo_root / "deploy" / "cloudrun-deploy.sh").is_file()
    assert (repo_root / "docs" / "CLOUD_RUN_DEPLOYMENT.md").is_file()

    dockerignore = (repo_root / ".dockerignore").read_text(encoding="utf-8")
    assert ".env" in dockerignore
    assert "frontend/node_modules" in dockerignore

    nginx_conf = (repo_root / "deploy" / "nginx.default.conf.template").read_text(encoding="utf-8")
    assert "proxy_ssl_server_name on;" in nginx_conf
    assert "proxy_set_header Host $proxy_host;" in nginx_conf

    deploy_sh = (repo_root / "deploy" / "cloudrun-deploy.sh").read_text(encoding="utf-8")
    assert "--file " not in deploy_sh
    assert "--session-affinity" in deploy_sh
    assert "--timeout 3600" in deploy_sh

    dockerfile = (repo_root / "deploy" / "Dockerfile.cloudrun").read_text(encoding="utf-8")
    assert "useradd --uid 1001" in dockerfile
    assert "chmod 700 /var/bugforge/control" in dockerfile
    assert "chmod 711 /var/bugforge/workspaces" in dockerfile
    assert "chmod 700 /app/backend" in dockerfile
