import {
  CodeDiffReview,
  FileNode,
  GovernanceAudit,
  GroundTruthIncident,
  IncidentTicket,
  JuryVerdict,
  RepoSourceType,
  RoleTrack,
  SessionConfig,
  TaskType
} from "./schemas";

export type { TaskType };

export type AssessmentStatus = "ACTIVE" | "STOPPED";

export interface AssessmentItem {
  assessment_id: string;
  invite_code: string;
  title: string;
  organization_name: string;
  role_track: RoleTrack;
  task_type: TaskType;
  repo_source_type: RepoSourceType;
  repo_source_ref: string;
  difficulty: string;
  time_limit_minutes: number;
  status?: AssessmentStatus;
  ai_harness_enabled: boolean;
  sandbox_gemini_api_enabled?: boolean;
  candidate_chat_instructions?: string;
  candidate_chat_skill_md?: string;
  candidate_chat_skills?: string[];
  candidate_gemini_model?: string;
  candidate_api_key?: string | null;
  problem_statement_md?: string;
  assessment_guidelines_md?: string;
  allow_direct_coding_agent?: boolean;
  ai_prompt_budget: number | null;
  custom_instructions: string;
  staged_ready?: boolean;
  scenario_injected?: boolean;
  created_at: string;
  candidate_count?: number;
  completed_count?: number;
  passed_count?: number;
  avg_score?: number | null;
}

export interface StageInitResponse {
  staged_ready: boolean;
  baseline_commit_sha: string;
  tree: FileNode[];
}

export interface StageUploadResponse {
  staged_ready: boolean;
  file_count: number;
  baseline_commit_sha: string;
  tree: FileNode[];
}

export interface WorkspaceFilesResponse {
  tree: FileNode[];
  staged_ready: boolean;
  scenario_injected: boolean;
}

export interface StageInjectResponse {
  scenario_injected: boolean;
  incident_commit_sha: string;
  incident_diff: string;
  files_changed: string[];
  ground_truth: GroundTruthIncident | null;
  incident_ticket: IncidentTicket | null;
}

export interface StagePreviewResponse {
  staged_ready: boolean;
  scenario_injected: boolean;
  incident_diff: string;
  files_changed: string[];
  ground_truth: GroundTruthIncident | null;
  incident_ticket: IncidentTicket | null;
}

export interface StageClearResponse {
  cleared?: boolean;
  staged_ready: boolean;
  scenario_injected: boolean;
}

export interface AssessmentStopResponse {
  assessment: AssessmentItem;
  stopped_sessions: number;
}

export interface AssessmentRestartResponse {
  assessment: AssessmentItem;
  restarted_sessions: number;
}

export interface AssessmentDeleteResponse {
  deleted: boolean;
  assessment_id: string;
  deleted_sessions: number;
}

export interface SessionLifecycleResponse {
  session: SessionConfig;
}

export interface SessionDeleteResponse {
  deleted: boolean;
  session_id: string;
}

export interface AssessmentPolicyUpdatePayload {
  ai_harness_enabled?: boolean;
  sandbox_gemini_api_enabled?: boolean;
  candidate_chat_instructions?: string;
  candidate_chat_skill_md?: string;
  candidate_chat_skills?: string[];
  candidate_gemini_model?: string;
  candidate_api_key?: string | null;
  problem_statement_md?: string;
  assessment_guidelines_md?: string;
  ai_prompt_budget?: number | null;
}

export type PlatformAgentCategory =
  | "scenario"
  | "observer"
  | "judge"
  | "reviewer"
  | "synthesizer";

export interface PlatformAgentConfig {
  agent_id: string;
  display_name: string;
  category: PlatformAgentCategory;
  description: string;
  model: string;
  system_instructions: string;
  skill_markdown: string;
  weight: number | null;
  enabled: boolean;
  updated_at: string;
}

export interface PlatformAgentUpdatePayload {
  model?: string;
  system_instructions?: string;
  skill_markdown?: string;
  weight?: number | null;
  enabled?: boolean;
}

export interface SubmissionRow {
  session_id: string;
  assessment_id: string | null;
  assessment_title: string;
  candidate_name: string;
  candidate_email: string;
  role_track: RoleTrack;
  task_type: string;
  status: string;
  created_at: string;
  submitted_at: string | null;
  event_count: number;
  human_authorship_ratio: number;
  overall_score: number | null;
  passed: boolean | null;
  recommendation: string | null;
  ai_collaboration_profile: string | null;
}

export interface TimelineEvent {
  event_id: string;
  seq: number;
  timestamp: string;
  event_type: string;
  actor: string;
  payload: Record<string, unknown>;
}

export interface OrganizerReport {
  session: SessionConfig & {
    candidate_id?: string | null;
    candidate_name?: string | null;
    candidate_email?: string | null;
    assessment_title?: string | null;
    task_type?: TaskType | string;
  };
  verdict: JuryVerdict | null;
  code_diff_review?: CodeDiffReview | null;
  governance_audit?: GovernanceAudit | null;
  organizer_chat_policy?: {
    ai_harness_enabled: boolean;
    allow_direct_coding_agent: boolean;
    sandbox_gemini_api_enabled: boolean;
    candidate_gemini_model: string;
    candidate_chat_skills: string[];
    candidate_chat_instructions: string;
    candidate_chat_skill_md?: string;
    candidate_api_key?: string | null;
    ai_prompt_budget: number | null;
    ai_token_budget: number | null;
  };
  ground_truth: {
    root_cause_summary: string;
    canonical_fix_summary: string;
    expected_diagnostic_sequence: string[];
  } | null;
  execution_metrics: {
    files_read_before_first_edit: string[];
    total_file_reads: number;
    total_file_edits: number;
    total_terminal_cmds: number;
    total_test_runs: number;
    manual_lines_changed: number;
    ai_lines_changed: number;
    human_authorship_ratio: number;
    ran_tests_before_first_edit: boolean;
    ran_tests_after_last_edit: boolean;
    submitted_hypothesis: boolean;
    used_custom_agent_script: boolean;
    observed_feedback: string[];
  };
  ai_collab_metrics: {
    total_ai_prompts: number;
    total_ai_diffs_applied: number;
    hypothesis_first_ratio: number;
    context_specificity_ratio: number;
    verification_rigor_ratio: number;
    lazy_prompt_count: number;
    profile: string;
    observed_feedback: string[];
  };
  final_diff: {
    unified_diff: string;
    files_changed: string[];
    lines_added: number;
    lines_removed: number;
  };
  timeline: TimelineEvent[];
}
