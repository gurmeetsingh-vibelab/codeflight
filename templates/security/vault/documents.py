"""Tenant-isolated document repository."""

from __future__ import annotations

from dataclasses import dataclass

from vault.auth import Principal


class AccessDeniedError(Exception):
    """Raised when a principal attempts to access another tenant's document."""


class DocumentNotFoundError(Exception):
    """Raised when a document ID does not exist."""


@dataclass(frozen=True)
class Document:
    doc_id: str
    tenant_id: str
    title: str
    content: str


class DocumentStore:
    """In-memory multi-tenant document store."""

    def __init__(self) -> None:
        self._docs: dict[str, Document] = {
            "1041": Document("1041", "acme", "Acme Q3 Invoice", "Total: $42,000"),
            "1042": Document("1042", "globex", "Globex Payroll Audit", "Confidential: $180,000"),
        }

    def get_document(self, doc_id: str, principal: Principal) -> Document:
        doc = self._docs.get(doc_id)
        if doc is None:
            raise DocumentNotFoundError(f"Document {doc_id} not found")
        if doc.tenant_id != principal.tenant_id:
            raise AccessDeniedError("Cross-tenant document access denied")
        return doc
