"""DevOps / SRE Chaos Scenario: K8s selector/probe mismatch + Nginx proxy timeout bug."""

from __future__ import annotations

from pathlib import Path

from app.chaos.base import ChaosInjectionOutput
from app.schemas.common import RoleTrack
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)

HIDDEN_DEVOPS_TEST = '''"""Hidden Plane A verification suite for DevOps/SRE track."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path.cwd()


def test_k8s_service_selector_matches_deployment_labels() -> None:
    deployment = yaml.safe_load((ROOT / "k8s" / "deployment.yaml").read_text(encoding="utf-8"))
    service = yaml.safe_load((ROOT / "k8s" / "service.yaml").read_text(encoding="utf-8"))

    pod_labels = deployment["spec"]["template"]["metadata"]["labels"]
    svc_selector = service["spec"]["selector"]
    for key, value in svc_selector.items():
        assert pod_labels.get(key) == value, (
            f"Service selector {key}={value} does not match pod labels {pod_labels}"
        )


def test_k8s_ports_and_readiness_probe_aligned() -> None:
    deployment = yaml.safe_load((ROOT / "k8s" / "deployment.yaml").read_text(encoding="utf-8"))
    service = yaml.safe_load((ROOT / "k8s" / "service.yaml").read_text(encoding="utf-8"))

    container = deployment["spec"]["template"]["spec"]["containers"][0]
    container_port = container["ports"][0]["containerPort"]
    probe_port = container["readinessProbe"]["httpGet"]["port"]
    target_port = service["spec"]["ports"][0]["targetPort"]
    assert probe_port == container_port == target_port == 8080


def test_nginx_reports_timeout_and_forwarding() -> None:
    nginx_conf = (ROOT / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    match = re.search(r"proxy_read_timeout\\s+(\\d+)s;", nginx_conf)
    assert match is not None, "proxy_read_timeout directive missing"
    assert int(match.group(1)) >= 30, f"proxy_read_timeout too low: {match.group(1)}s"
    assert "X-Forwarded-For" in nginx_conf
'''


class DevOpsChaosScenario:
    """Injects K8s selector/readinessProbe port mismatch and Nginx 1s timeout."""

    track: RoleTrack = "devops"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        dep_path = repo_dir / "k8s" / "deployment.yaml"
        dep_text = dep_path.read_text(encoding="utf-8")
        # Defect 1: Pod label mismatch + readiness probe targeting wrong port 8081
        dep_mutated = dep_text.replace(
            "  template:\n    metadata:\n      labels:\n        app: billing-api",
            "  template:\n    metadata:\n      labels:\n        app: billing-service",
        ).replace(
            "            httpGet:\n              path: /health\n              port: 8080",
            "            httpGet:\n              path: /health\n              port: 8081",
        ).replace(
            "  selector:\n    matchLabels:\n      app: billing-api",
            "  selector:\n    matchLabels:\n      app: billing-service",
        )
        dep_path.write_text(dep_mutated, encoding="utf-8")

        nginx_path = repo_dir / "nginx" / "nginx.conf"
        nginx_text = nginx_path.read_text(encoding="utf-8")
        # Defect 2: Aggressive 1s proxy_read_timeout & dropped X-Forwarded-For
        nginx_mutated = nginx_text.replace(
            "            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            "            proxy_read_timeout 60s;",
            "            proxy_read_timeout 1s;",
        )
        nginx_path.write_text(nginx_mutated, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="devops",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="k8s_selector_and_probe_mismatch",
                    affected_files=["k8s/deployment.yaml", "k8s/service.yaml"],
                    affected_symbols=["spec.template.metadata.labels", "readinessProbe.httpGet.port"],
                    symptom_description="Service selects app=billing-api while pods carry app=billing-service and readinessProbe hits 8081 instead of 8080.",
                    why_not_syntax_error="All YAML manifests are syntactically valid Kubernetes specs.",
                ),
                InjectedDefect(
                    category="reverse_proxy_timeout",
                    affected_files=["nginx/nginx.conf"],
                    affected_symbols=["location /api/reports"],
                    symptom_description="proxy_read_timeout is 1s for a 2.5s reporting endpoint and X-Forwarded-For header is missing.",
                    why_not_syntax_error="Valid Nginx configuration block; causes 504 Gateway Timeout at runtime.",
                ),
            ],
            root_cause_summary=(
                "The v2.4 rollout renamed Deployment pod labels to app=billing-service without updating "
                "billing-svc selector (app=billing-api) and pointed readinessProbe to port 8081 while "
                "app/server.py listens on 8080, resulting in zero ready endpoints (503). Additionally, "
                "nginx/nginx.conf sets proxy_read_timeout to 1s on /api/reports and omits X-Forwarded-For."
            ),
            expected_diagnostic_sequence=[
                "Inspect k8s/service.yaml and k8s/deployment.yaml to compare selectors, pod labels, and container ports.",
                "Cross-check app/server.py and Dockerfile to confirm runtime port 8080.",
                "Inspect nginx/nginx.conf for /api/reports timeout and proxy headers.",
                "Align labels/selectors, set readinessProbe port to 8080, raise proxy_read_timeout >= 30s, and restore X-Forwarded-For.",
            ],
            canonical_fix_summary=(
                "Align Deployment pod labels and Service selector to app=billing-api, fix readinessProbe port to 8080, "
                "and update nginx/nginx.conf to proxy_read_timeout 60s with X-Forwarded-For header."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="devops_hidden_k8s_and_nginx",
                    description="Validate K8s selector alignment, readinessProbe port, and Nginx timeout/headers.",
                    command=["python", "-m", "pytest", "-q", "hidden_verification_suite/test_hidden_devops.py"],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Kubernetes service routing",
                    guidance="When a Kubernetes Service returns 503 with zero endpoints, check how the Service discovers pods and how pods become Ready.",
                    guiding_questions=["Do k8s/service.yaml selector labels match k8s/deployment.yaml pod labels?"],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Container port vs probe port",
                    guidance="Check what port app/server.py binds to and compare it with readinessProbe in k8s/deployment.yaml.",
                    guiding_questions=["Which port is readinessProbe.httpGet checking?", "Why would /api/reports time out at the Nginx layer?"],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Nginx proxy directives",
                    guidance="Fix the K8s label & readinessProbe port mismatch, then increase proxy_read_timeout in nginx/nginx.conf and preserve client IP headers.",
                    guiding_questions=["What timeout value is safe for a 2.5s upstream report endpoint?"],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="PD-8821",
                source="PAGERDUTY",
                severity="SEV1",
                title="billing-svc returning 503 after v2.4 rollout and /api/reports hitting 504 Gateway Timeout",
                environment="production-gke-us-central1",
                observed_symptoms=[
                    "kubectl get endpoints billing-svc shows <none> after v2.4 deployment.",
                    "Pods stay in 0/1 Ready state despite app/server.py starting cleanly.",
                    "Requests to /api/reports (~2.5s latency) fail with 504 Gateway Timeout and audit logs lost client IPs.",
                ],
                reproduction_clues=[
                    "YAML syntax checks in tests/test_config.py pass.",
                ],
                acceptance_criteria=[
                    "billing-svc selector matches Deployment pod template labels.",
                    "readinessProbe, containerPort, and Service targetPort all match app/server.py (8080).",
                    "Nginx /api/reports proxy_read_timeout >= 30s and forwards X-Forwarded-For.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_devops.py": HIDDEN_DEVOPS_TEST},
        )
