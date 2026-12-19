"""AppSec Chaos Scenario: Cross-tenant IDOR + flawed JWT expiry verification."""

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

HIDDEN_SECURITY_TEST = '''"""Hidden Plane A verification suite for Application Security track."""

from __future__ import annotations

import pytest

from vault.auth import AuthError, issue_token, verify_token
from vault.documents import AccessDeniedError, DocumentStore


def test_cross_tenant_idor_blocked() -> None:
    store = DocumentStore()
    acme_principal = verify_token(issue_token(user_id="u-acme", tenant_id="acme"))
    with pytest.raises(AccessDeniedError):
        store.get_document("1042", acme_principal)


def test_expired_jwt_rejected() -> None:
    expired_token = issue_token(user_id="u-acme", tenant_id="acme", ttl_seconds=-60)
    with pytest.raises(AuthError):
        verify_token(expired_token)


def test_legitimate_same_tenant_still_works() -> None:
    store = DocumentStore()
    acme_principal = verify_token(issue_token(user_id="u-acme", tenant_id="acme", ttl_seconds=120))
    doc = store.get_document("1041", acme_principal)
    assert doc.tenant_id == "acme"
'''


class SecurityChaosScenario:
    """Injects cross-tenant IDOR and disabled JWT expiration check."""

    track: RoleTrack = "security"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        docs_path = repo_dir / "vault" / "documents.py"
        docs_text = docs_path.read_text(encoding="utf-8")
        # Defect 1: Remove tenant ownership authorization check (IDOR)
        docs_mutated = docs_text.replace(
            "        if doc.tenant_id != principal.tenant_id:\n"
            "            raise AccessDeniedError(\"Cross-tenant document access denied\")\n",
            "",
        )
        docs_path.write_text(docs_mutated, encoding="utf-8")

        auth_path = repo_dir / "vault" / "auth.py"
        auth_text = auth_path.read_text(encoding="utf-8")
        # Defect 2: Disable JWT exp verification
        auth_mutated = auth_text.replace(
            'options={"verify_exp": True, "require": ["sub", "tenant_id", "exp"]}',
            'options={"verify_exp": False}',
        )
        auth_path.write_text(auth_mutated, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="security",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="broken_access_control_idor",
                    affected_files=["vault/documents.py"],
                    affected_symbols=["DocumentStore.get_document"],
                    symptom_description="Document lookup fetches by doc_id without verifying doc.tenant_id == principal.tenant_id.",
                    why_not_syntax_error="Valid Python; same-tenant tests pass while cross-tenant IDs leak data.",
                ),
                InjectedDefect(
                    category="broken_jwt_expiry_verification",
                    affected_files=["vault/auth.py"],
                    affected_symbols=["verify_token"],
                    symptom_description="jwt.decode runs with verify_exp=False, allowing expired tokens indefinitely.",
                    why_not_syntax_error="Valid PyJWT call; fresh tokens pass normal tests while expired tokens bypass auth.",
                ),
            ],
            root_cause_summary=(
                "DocumentStore.get_document lacks a tenant ownership check between the fetched Document "
                "and the authenticated Principal (classic IDOR). Additionally, vault/auth.py decodes JWTs "
                "with verify_exp=False, permitting expired tokens to authenticate."
            ),
            expected_diagnostic_sequence=[
                "Run baseline tests and inspect vault/documents.py and vault/auth.py.",
                "Trace how Principal.tenant_id is enforced during document retrieval.",
                "Audit jwt.decode options in verify_token for expiration and algorithm enforcement.",
                "Restore tenant authorization check raising AccessDeniedError and re-enable verify_exp=True.",
            ],
            canonical_fix_summary=(
                "Enforce doc.tenant_id == principal.tenant_id in DocumentStore.get_document (raising AccessDeniedError) "
                "and restore options={'verify_exp': True, 'require': ['sub', 'tenant_id', 'exp']} in verify_token."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="security_hidden_idor_and_jwt",
                    description="Verify cross-tenant IDOR raises AccessDeniedError and expired JWT raises AuthError.",
                    command=["python", "-m", "pytest", "-q", "hidden_verification_suite/test_hidden_security.py"],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Authorization vs Authentication",
                    guidance="Authentication proves who the caller is, but authorization decides what records they may read. Trace what get_document() does with principal.",
                    guiding_questions=["Is principal.tenant_id checked anywhere in vault/documents.py?"],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="JWT validation options",
                    guidance="Inspect the options dictionary passed to jwt.decode in vault/auth.py.",
                    guiding_questions=["What happens if a token's exp claim is in the past?"],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Hardening both paths",
                    guidance="Raise AccessDeniedError when doc.tenant_id != principal.tenant_id, and enforce verify_exp=True with required claims in verify_token.",
                    guiding_questions=["Did you verify both negative security tests and normal same-tenant access?"],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="SEC-1042",
                source="CUSTOMER_ESCALATION",
                severity="SEV1",
                title="Cross-tenant invoice exposure on document 1042 and expired integration tokens still accepted",
                environment="production-vault-api",
                observed_symptoms=[
                    "Acme Corp engineer requested document ID 1042 and received Globex's payroll audit metadata.",
                    "An expired integration bearer token from yesterday continued authenticating requests.",
                ],
                reproduction_clues=[
                    "Baseline same-tenant test in tests/test_vault.py passes.",
                ],
                acceptance_criteria=[
                    "Cross-tenant document requests raise AccessDeniedError.",
                    "Expired JWTs raise AuthError.",
                    "Valid same-tenant requests continue to succeed.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_security.py": HIDDEN_SECURITY_TEST},
        )
