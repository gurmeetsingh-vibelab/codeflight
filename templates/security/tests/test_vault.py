"""Baseline unit tests for the Document Vault security template."""

from __future__ import annotations

from vault.auth import issue_token, verify_token
from vault.documents import DocumentStore


def test_same_tenant_access_succeeds() -> None:
    store = DocumentStore()
    token = issue_token(user_id="u-1", tenant_id="acme")
    principal = verify_token(token)
    doc = store.get_document("1041", principal)
    assert doc.title == "Acme Q3 Invoice"
