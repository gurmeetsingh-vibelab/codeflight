"""Shared base models, literals, and UTC utilities for BugForge schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

RoleTrack = Literal[
    # Industry Engineering Tracks
    "sde",
    "frontend",
    "fullstack",
    "data_engineering",
    "devops",
    "security",
    "qa",
    "mlops",
    "aiops",
    "greenfield",
    # University & Academic Tracks
    "cs_foundations",
    "dsa_algorithms",
    "systems_os",
    "dbms_sql",
    "software_capstone",
]
OperatingMode = Literal["PREP_MODE", "EVAL_MODE"]
RepoSourceType = Literal[
    "TEMPLATE",
    "GITHUB_URL",
    "LOCAL_DIR",
    "EMPTY_PROJECT",
    "UPLOADED_FOLDER",
]
TaskType = Literal[
    # Production & Diagnostics
    "BUG_FIX",
    "PERFORMANCE_OPTIMIZATION",
    "SECURITY_AUDIT",
    "PIPELINE_FLOW_BUG",
    # Architecture & Build
    "FEATURE_IMPROVEMENT",
    "ARCHITECTURE_DESIGN",
    "NEW_PROJECT",
    "TEST_ENGINEERING",
    # Academic & Core CS
    "CODE_COMPREHENSION",
    "ALGORITHMIC_SYSTEMS",
]
DifficultyLevel = Literal[
    # University & Academic Cohorts
    "academic_foundations",
    "academic_core",
    "academic_upper",
    "academic_capstone",
    # Industry Engineering Levels
    "junior",
    "mid",
    "senior",
    "staff",
]
SessionStatus = Literal[
    "PROVISIONING",
    "ACTIVE",
    "SUBMITTED",
    "EVALUATING",
    "COMPLETED",
    "EXPIRED",
    "FAILED",
]


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(UTC)


def new_uuid() -> str:
    """Generate a string UUIDv4."""
    return str(uuid4())


class StrictModel(BaseModel):
    """Base Pydantic v2 model forbidding unexpected fields."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
