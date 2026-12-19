/**
 * Standardized Industry & University catalog for Role Tracks, Engineering Task Types,
 * and Assessment Levels across CodeFlight Organizer and Candidate views.
 */

import { DifficultyLevel, RoleTrack, TaskType } from "../types/schemas";

export interface RoleTrackOption {
  id: RoleTrack;
  label: string;
  hint: string;
  group: "industry" | "university";
}

export interface TaskTypeOption {
  id: TaskType;
  label: string;
  shortLabel: string;
  group: "Production & Diagnostics" | "Architecture & Build" | "Academic & Core CS";
}

export interface DifficultyLevelOption {
  id: DifficultyLevel;
  label: string;
  shortLabel: string;
  group: "Industry Engineering Levels" | "University & Academic Levels";
}

export const ROLE_TRACK_OPTIONS: RoleTrackOption[] = [
  // Industry Engineering Tracks
  { id: "sde", label: "Backend & Systems", hint: "APIs, Services & Concurrency", group: "industry" },
  { id: "frontend", label: "Frontend & Web UI", hint: "React, TypeScript & State", group: "industry" },
  { id: "fullstack", label: "Full-Stack", hint: "End-to-End Web Apps", group: "industry" },
  { id: "data_engineering", label: "Data Engineering", hint: "ETL, SQL & Pipelines", group: "industry" },
  { id: "devops", label: "DevOps / SRE", hint: "Cloud, K8s & Reliability", group: "industry" },
  { id: "security", label: "AppSec", hint: "Auth, Threat & Defense", group: "industry" },
  { id: "qa", label: "QA & SDET", hint: "Test Suites & Quality", group: "industry" },
  { id: "mlops", label: "ML & AI Systems", hint: "Inference & Feature Flows", group: "industry" },
  { id: "aiops", label: "AIOps", hint: "Alerts, Telemetry & Triage", group: "industry" },
  { id: "greenfield", label: "Greenfield Build", hint: "New Project from Scratch", group: "industry" },
  // University & Academic Tracks
  {
    id: "cs_foundations",
    label: "CS Fundamentals",
    hint: "Core Programming & Logic",
    group: "university"
  },
  {
    id: "dsa_algorithms",
    label: "Data Structures & Algos",
    hint: "Applied DSA & Complexity",
    group: "university"
  },
  {
    id: "systems_os",
    label: "Systems, OS & Networks",
    hint: "Memory, Threads & Sockets",
    group: "university"
  },
  {
    id: "dbms_sql",
    label: "Databases & SQL Lab",
    hint: "Schemas, Queries & ACID",
    group: "university"
  },
  {
    id: "software_capstone",
    label: "Software Eng. Capstone",
    hint: "Multi-Module Team Project",
    group: "university"
  }
];

export const TASK_TYPE_OPTIONS: TaskTypeOption[] = [
  // Production & Diagnostics
  {
    id: "BUG_FIX",
    label: "Production Defect Investigation & Root-Cause Fix",
    shortLabel: "Defect Investigation",
    group: "Production & Diagnostics"
  },
  {
    id: "PERFORMANCE_OPTIMIZATION",
    label: "Performance Profiling & Latency Optimization",
    shortLabel: "Performance Optimization",
    group: "Production & Diagnostics"
  },
  {
    id: "SECURITY_AUDIT",
    label: "Security Vulnerability Audit & Remediation",
    shortLabel: "Security Remediation",
    group: "Production & Diagnostics"
  },
  {
    id: "PIPELINE_FLOW_BUG",
    label: "Data, ML & CI/CD Pipeline Failure Recovery",
    shortLabel: "Pipeline Recovery",
    group: "Production & Diagnostics"
  },
  // Architecture & Build
  {
    id: "FEATURE_IMPROVEMENT",
    label: "Feature Implementation & API Extension",
    shortLabel: "Feature Extension",
    group: "Architecture & Build"
  },
  {
    id: "ARCHITECTURE_DESIGN",
    label: "System Refactoring & Modular Architecture",
    shortLabel: "Architecture & Refactor",
    group: "Architecture & Build"
  },
  {
    id: "NEW_PROJECT",
    label: "Greenfield Application Build (From Scratch)",
    shortLabel: "Greenfield Build",
    group: "Architecture & Build"
  },
  {
    id: "TEST_ENGINEERING",
    label: "Test Suite Hardening & Edge-Case Verification",
    shortLabel: "Test Hardening",
    group: "Architecture & Build"
  },
  // Academic & Core CS
  {
    id: "CODE_COMPREHENSION",
    label: "Codebase Comprehension & Guided Debugging",
    shortLabel: "Code Comprehension",
    group: "Academic & Core CS"
  },
  {
    id: "ALGORITHMIC_SYSTEMS",
    label: "Applied Data Structures & Core Implementation",
    shortLabel: "Applied DSA",
    group: "Academic & Core CS"
  }
];

export const DIFFICULTY_LEVEL_OPTIONS: DifficultyLevelOption[] = [
  // University & Academic Levels
  {
    id: "academic_foundations",
    label: "Academic — Foundations (Introductory CS)",
    shortLabel: "Foundations (CS1)",
    group: "University & Academic Levels"
  },
  {
    id: "academic_core",
    label: "Academic — Core CS (Data Structures & OOP)",
    shortLabel: "Core CS",
    group: "University & Academic Levels"
  },
  {
    id: "academic_upper",
    label: "Academic — Upper-Division Systems & Lab",
    shortLabel: "Upper-Division",
    group: "University & Academic Levels"
  },
  {
    id: "academic_capstone",
    label: "Academic — Senior Capstone & Graduate Readiness",
    shortLabel: "Capstone / Grad",
    group: "University & Academic Levels"
  },
  // Industry Engineering Levels
  {
    id: "junior",
    label: "Industry — Entry-Level / New Grad (L3)",
    shortLabel: "Entry / New Grad",
    group: "Industry Engineering Levels"
  },
  {
    id: "mid",
    label: "Industry — Mid-Level Engineer (L4)",
    shortLabel: "Mid-Level (L4)",
    group: "Industry Engineering Levels"
  },
  {
    id: "senior",
    label: "Industry — Senior Engineer (L5)",
    shortLabel: "Senior (L5)",
    group: "Industry Engineering Levels"
  },
  {
    id: "staff",
    label: "Industry — Staff / Principal Engineer (L6+)",
    shortLabel: "Staff+ (L6+)",
    group: "Industry Engineering Levels"
  }
];

export function formatTrackLabel(track: string): string {
  return ROLE_TRACK_OPTIONS.find((t) => t.id === track)?.label ?? track.replace(/_/g, " ").toUpperCase();
}

export function formatTaskTypeLabel(taskType?: string): string {
  if (!taskType) return "";
  return (
    TASK_TYPE_OPTIONS.find((t) => t.id === taskType)?.shortLabel ??
    taskType.replace(/_/g, " ")
  );
}

export function formatDifficultyLabel(level?: string): string {
  if (!level) return "";
  return (
    DIFFICULTY_LEVEL_OPTIONS.find((d) => d.id === level)?.shortLabel ??
    level.replace(/_/g, " ")
  );
}
