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

export type EvaluationContext = "UNIVERSITY_EXAM" | "INDUSTRY_HIRING";

export type VoiceVivaDepth = "CONCISE" | "STANDARD" | "DEEP_DIVE";

export interface ScoringRubricConfig {
  preset_id: string;
  evaluation_context: EvaluationContext;
  weight_patch_and_tests: number;
  weight_root_cause: number;
  weight_ai_collab: number;
  weight_voice_viva: number;
  voice_viva_separate_score: boolean;
  pass_threshold: number;
  require_must_pass_tests: boolean;
}

export interface ScoringBreakdown {
  preset_id: string;
  calibration_label: string;
  evaluation_context: EvaluationContext;
  applied_weights: Record<string, number>;
  pass_threshold: number;
  require_must_pass_tests: boolean;
  academic_band?: string | null;
  voice_viva_score?: number | null;
  voice_viva_blended: boolean;
  role_focus_notes: string[];
}

export interface ScoringPresetDefinition {
  preset_id: string;
  label: string;
  evaluation_context: EvaluationContext;
  target_levels: string[];
  description: string;
  rubric: ScoringRubricConfig;
  expectations: string[];
}

export interface ScoringGuidelinesPayload {
  overview: string;
  anti_inflation_rules: string[];
  presets: ScoringPresetDefinition[];
  role_modifiers: Array<{
    role_track: string;
    label: string;
    focus_summary: string;
    weight_emphasis: string;
  }>;
  voice_viva_guidelines: {
    overview: string;
    dimensions: Array<{ name: string; description: string }>;
    depth_modes: Array<{
      mode: string;
      label: string;
      recommended_max_followups: number;
      description: string;
    }>;
    separation_policy: string;
  };
  academic_bands: Array<{ band: string; rule: string }>;
  hiring_bands: Array<{ band: string; rule: string }>;
}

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
  screen_observer_enabled?: boolean;
  screen_capture_interval_seconds?: number;
  voice_viva_enabled?: boolean;
  voice_viva_questions?: string[];
  voice_viva_depth?: VoiceVivaDepth;
  voice_viva_max_followups?: number;
  scoring_rubric?: ScoringRubricConfig | null;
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
  screen_observer_enabled?: boolean;
  screen_capture_interval_seconds?: number;
  voice_viva_enabled?: boolean;
  voice_viva_questions?: string[];
  voice_viva_depth?: VoiceVivaDepth;
  voice_viva_max_followups?: number;
  scoring_rubric?: ScoringRubricConfig | null;
}

export type PlatformAgentCategory =
  | "scenario"
  | "observer"
  | "interviewer"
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

export type ScreenFocusState =
  | "ON_TASK"
  | "DOCUMENTATION"
  | "OFF_TASK"
  | "EXTERNAL_AI_DETECTED"
  | "IDLE";

export interface ScreenFrameObservation {
  observation_id: string;
  session_id: string;
  captured_at: string;
  source: string;
  active_file: string | null;
  focus_state: ScreenFocusState;
  activity_summary: string;
  workspace_comprehension_signal: string;
  integrity_flags: string[];
  confidence: number;
  has_frame_image: boolean;
  frame_filename: string | null;
  engine: string;
}

export interface ScreenObservationSummary {
  total_observations: number;
  frame_count: number;
  on_task_pct: number;
  off_task_count: number;
  integrity_flag_count: number;
  focus_breakdown: Record<string, number>;
  narrative_summary: string;
  observations: ScreenFrameObservation[];
}

export interface VoiceRubricScores {
  code_comprehension_score: number;
  root_cause_clarity_score: number;
  architecture_depth_score: number;
  communication_clarity_score: number;
  overall_score: number;
}

export interface VoiceResponseRecord {
  response_id: string;
  session_id: string;
  question_index: number;
  question_text: string;
  submitted_at: string;
  duration_seconds: number;
  has_audio: boolean;
  audio_filename: string | null;
  audio_mime_type: string | null;
  transcript: string;
  scores: VoiceRubricScores;
  strengths: string[];
  gaps_and_followups: string[];
  ai_follow_up_question: string;
  is_follow_up?: boolean;
  followup_number?: number;
  follow_up_limit_reached?: boolean;
  calibration_level?: string;
  engine: string;
}

export interface VoiceVivaSummary {
  total_questions: number;
  answered_count: number;
  avg_overall_score: number | null;
  avg_code_comprehension: number | null;
  avg_root_cause_clarity: number | null;
  avg_architecture_depth: number | null;
  avg_communication_clarity: number | null;
  voice_viva_depth?: string;
  voice_viva_max_followups?: number;
  calibration_label?: string;
  executive_summary: string;
  responses: VoiceResponseRecord[];
}

export interface OrganizerReport {
  session: SessionConfig & {
    candidate_id?: string | null;
    candidate_name?: string | null;
    candidate_email?: string | null;
    assessment_title?: string | null;
    task_type?: TaskType | string;
  };
  verdict: (JuryVerdict & { scoring_breakdown?: ScoringBreakdown | null }) | null;
  scoring_breakdown?: ScoringBreakdown | null;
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
  screen_observations?: ScreenObservationSummary | null;
  voice_viva?: VoiceVivaSummary | null;
}
