import { z } from "zod";

export const RoleTrackSchema = z.enum([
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
  "cs_foundations",
  "dsa_algorithms",
  "systems_os",
  "dbms_sql",
  "software_capstone"
]);
export type RoleTrack = z.infer<typeof RoleTrackSchema>;

export const OperatingModeSchema = z.enum(["PREP_MODE", "EVAL_MODE"]);
export type OperatingMode = z.infer<typeof OperatingModeSchema>;

export const RepoSourceTypeSchema = z.enum([
  "TEMPLATE",
  "GITHUB_URL",
  "LOCAL_DIR",
  "EMPTY_PROJECT",
  "UPLOADED_FOLDER"
]);
export type RepoSourceType = z.infer<typeof RepoSourceTypeSchema>;

export const TaskTypeSchema = z.enum([
  "BUG_FIX",
  "PERFORMANCE_OPTIMIZATION",
  "SECURITY_AUDIT",
  "PIPELINE_FLOW_BUG",
  "FEATURE_IMPROVEMENT",
  "ARCHITECTURE_DESIGN",
  "NEW_PROJECT",
  "TEST_ENGINEERING",
  "CODE_COMPREHENSION",
  "ALGORITHMIC_SYSTEMS"
]);
export type TaskType = z.infer<typeof TaskTypeSchema>;

export const DifficultyLevelSchema = z.enum([
  "academic_foundations",
  "academic_core",
  "academic_upper",
  "academic_capstone",
  "junior",
  "mid",
  "senior",
  "staff"
]);
export type DifficultyLevel = z.infer<typeof DifficultyLevelSchema>;

export const EvaluationContextSchema = z.enum(["UNIVERSITY_EXAM", "INDUSTRY_HIRING"]);
export type EvaluationContext = z.infer<typeof EvaluationContextSchema>;

export const VoiceVivaDepthSchema = z.enum(["CONCISE", "STANDARD", "DEEP_DIVE"]);
export type VoiceVivaDepth = z.infer<typeof VoiceVivaDepthSchema>;

export const SessionConfigSchema = z.object({
  session_id: z.string(),
  role_track: RoleTrackSchema,
  mode: OperatingModeSchema,
  repo_source_type: RepoSourceTypeSchema,
  repo_source_ref: z.string(),
  difficulty: DifficultyLevelSchema,
  time_limit_minutes: z.number().nullable(),
  ai_harness_enabled: z.boolean(),
  sandbox_gemini_api_enabled: z.boolean().optional().default(true),
  candidate_chat_instructions: z.string().optional().default(""),
  candidate_chat_skill_md: z.string().optional().default(""),
  candidate_chat_skills: z.array(z.string()).optional().default([]),
  candidate_gemini_model: z.string().optional().default("gemini-2.5-flash"),
  problem_statement_md: z.string().optional().default(""),
  assessment_guidelines_md: z.string().optional().default(""),
  allow_direct_coding_agent: z.boolean().optional().default(false),
  candidate_api_key: z.string().nullable().optional(),
  ai_prompt_budget: z.number().nullable(),
  ai_token_budget: z.number().nullable(),
  candidate_id: z.string().nullable().optional(),
  candidate_name: z.string().nullable().optional(),
  candidate_email: z.string().nullable().optional(),
  assessment_id: z.string().nullable().optional(),
  assessment_title: z.string().nullable().optional(),
  screen_observer_enabled: z.boolean().optional(),
  screen_capture_interval_seconds: z.number().optional(),
  voice_viva_enabled: z.boolean().optional(),
  voice_viva_questions: z.array(z.string()).optional(),
  voice_viva_depth: VoiceVivaDepthSchema.optional(),
  voice_viva_max_followups: z.number().optional(),
  scoring_rubric: z.record(z.unknown()).nullable().optional(),
  task_type: TaskTypeSchema.optional(),
  status: z.string(),
  created_at: z.string(),
  expires_at: z.string().nullable()
});
export type SessionConfig = z.infer<typeof SessionConfigSchema>;

export const IncidentTicketSchema = z.object({
  ticket_id: z.string(),
  source: z.enum(["PAGERDUTY", "JIRA", "CUSTOMER_ESCALATION"]),
  severity: z.enum(["SEV1", "SEV2", "SEV3"]),
  title: z.string(),
  reported_at: z.string(),
  environment: z.string(),
  observed_symptoms: z.array(z.string()),
  reproduction_clues: z.array(z.string()),
  acceptance_criteria: z.array(z.string())
});
export type IncidentTicket = z.infer<typeof IncidentTicketSchema>;

export const InjectedDefectSchema = z.object({
  defect_id: z.string(),
  category: z.string(),
  affected_files: z.array(z.string()),
  affected_symbols: z.array(z.string()).optional().default([]),
  symptom_description: z.string(),
  why_not_syntax_error: z.string().optional().default("")
});
export type InjectedDefect = z.infer<typeof InjectedDefectSchema>;

export const HiddenTestCommandSchema = z.object({
  test_id: z.string(),
  description: z.string(),
  command: z.array(z.string()),
  timeout_seconds: z.number().optional().default(30),
  weight: z.number().optional().default(1.0),
  must_pass: z.boolean().optional().default(true)
});
export type HiddenTestCommand = z.infer<typeof HiddenTestCommandSchema>;

export const GroundTruthIncidentSchema = z.object({
  incident_id: z.string().optional(),
  session_id: z.string().optional(),
  role_track: RoleTrackSchema.optional(),
  defect_count: z.number().optional(),
  defects: z.array(InjectedDefectSchema).optional().default([]),
  root_cause_summary: z.string(),
  expected_diagnostic_sequence: z.array(z.string()).optional().default([]),
  canonical_fix_summary: z.string(),
  hidden_verification_commands: z.array(HiddenTestCommandSchema).optional().default([]),
  incident_ticket: IncidentTicketSchema.optional()
});
export type GroundTruthIncident = z.infer<typeof GroundTruthIncidentSchema>;

export interface FileNode {
  name: string;
  path: string;
  type: "file" | "directory";
  children?: FileNode[];
}

export const FileRenameResponseSchema = z.object({
  old_path: z.string(),
  new_path: z.string(),
  renamed: z.boolean().optional().default(true)
});
export type FileRenameResponse = z.infer<typeof FileRenameResponseSchema>;

export const SandboxGeminiInfoSchema = z.object({
  session_id: z.string().optional(),
  enabled: z.boolean(),
  endpoint_url: z.string().optional(),
  api_key: z.string().nullable().optional(),
  key_source: z.string().nullable().optional(),
  env_var_name: z.string().optional(),
  allowed_model: z.string().optional(),
  prompts_used: z.number().optional(),
  prompt_budget: z.number().nullable().optional(),
  remaining_prompts: z.number().nullable().optional(),
  tokens_used: z.number().optional(),
  token_budget: z.number().nullable().optional(),
  remaining_tokens: z.number().nullable().optional(),
  live_gemini_configured: z.boolean().optional()
});
export type SandboxGeminiInfo = z.infer<typeof SandboxGeminiInfoSchema>;

export const EvidenceCitationSchema = z.object({
  event_id: z.string(),
  timestamp: z.string().nullable().optional(),
  quote_or_artifact: z.string(),
  assessment: z.enum(["POSITIVE", "NEUTRAL", "NEGATIVE"])
});

export const JudgeDeliberationSchema = z.object({
  judge_id: z.string(),
  judge_name: z.string(),
  weight: z.number(),
  score: z.number(),
  sub_scores: z.record(z.number()),
  passed_criteria: z.array(z.string()),
  failed_criteria: z.array(z.string()),
  evidence_citations: z.array(EvidenceCitationSchema),
  reasoning_trace: z.array(z.string())
});
export type JudgeDeliberation = z.infer<typeof JudgeDeliberationSchema>;

export const HiddenTestResultSchema = z.object({
  test_id: z.string(),
  passed: z.boolean(),
  exit_code: z.number(),
  output_excerpt: z.string(),
  duration_ms: z.number(),
  must_pass: z.boolean()
});

export const CodeDiffReviewSchema = z.object({
  summary: z.string(),
  strengths: z.array(z.string()),
  risks: z.array(z.string()),
  architectural_notes: z.array(z.string()),
  reviewed_by: z.string().optional().default("antigravity_code_diff_agent")
});
export type CodeDiffReview = z.infer<typeof CodeDiffReviewSchema>;

export const GovernanceAuditSchema = z.object({
  policy_compliant: z.boolean().optional().default(true),
  eval_mode_enforced: z.boolean().optional().default(true),
  secret_isolation_verified: z.boolean().optional().default(true),
  total_events_traced: z.number().optional().default(0),
  custom_agent_calls: z.number().optional().default(0),
  flags: z.array(z.string()).optional().default([])
});
export type GovernanceAudit = z.infer<typeof GovernanceAuditSchema>;

export const ScoringBreakdownSchema = z.object({
  preset_id: z.string(),
  calibration_label: z.string(),
  evaluation_context: EvaluationContextSchema,
  applied_weights: z.record(z.number()),
  pass_threshold: z.number(),
  require_must_pass_tests: z.boolean(),
  academic_band: z.string().nullable().optional(),
  voice_viva_score: z.number().nullable().optional(),
  voice_viva_blended: z.boolean(),
  role_focus_notes: z.array(z.string()).default([])
});
export type ScoringBreakdown = z.infer<typeof ScoringBreakdownSchema>;

export const JuryVerdictSchema = z.object({
  verdict_id: z.string(),
  session_id: z.string(),
  mode: OperatingModeSchema,
  overall_score: z.number(),
  passed: z.boolean(),
  recommendation: z.enum(["STRONG_HIRE", "HIRE", "LEAN_HIRE", "NO_HIRE"]),
  hidden_suite_results: z.array(HiddenTestResultSchema),
  deliberations: z.array(JudgeDeliberationSchema),
  synthesizer_summary: z.string(),
  synthesizer_reasoning_trace: z.array(z.string()),
  ai_collaboration_profile: z.string(),
  code_diff_review: CodeDiffReviewSchema.nullable().optional(),
  governance_audit: GovernanceAuditSchema.nullable().optional(),
  scoring_breakdown: ScoringBreakdownSchema.nullable().optional(),
  prep_debrief: z
    .object({
      ground_truth: z.object({
        root_cause_summary: z.string(),
        canonical_fix_summary: z.string(),
        expected_diagnostic_sequence: z.array(z.string())
      }),
      optimal_path_comparison: z.array(z.string()),
      coaching_recommendations: z.array(z.string())
    })
    .nullable(),
  evaluated_at: z.string()
});
export type JuryVerdict = z.infer<typeof JuryVerdictSchema>;

export const PlatformAgentCategorySchema = z.enum([
  "scenario",
  "observer",
  "interviewer",
  "judge",
  "reviewer",
  "synthesizer"
]);

export const PlatformAgentConfigSchema = z.object({
  agent_id: z.string(),
  display_name: z.string(),
  category: PlatformAgentCategorySchema,
  description: z.string(),
  model: z.string().default("gemini-2.5-flash"),
  system_instructions: z.string().default(""),
  skill_markdown: z.string().default(""),
  weight: z.number().nullable().optional().default(null),
  enabled: z.boolean().default(true),
  updated_at: z.string()
});

export const ScreenObserveResponseSchema = z.object({
  recorded: z.boolean(),
  observation_id: z.string(),
  captured_at: z.string(),
  has_frame_image: z.boolean()
});
export type ScreenObserveResponse = z.infer<typeof ScreenObserveResponseSchema>;

export const CandidateVoiceQuestionSchema = z.object({
  index: z.number(),
  category: z.string(),
  question: z.string(),
  answered: z.boolean(),
  followups_used: z.number().optional(),
  followups_remaining: z.number().optional()
});
export type CandidateVoiceQuestion = z.infer<typeof CandidateVoiceQuestionSchema>;

export const CandidateVoiceResponseItemSchema = z.object({
  response_id: z.string(),
  question_index: z.number(),
  question_text: z.string(),
  transcript: z.string(),
  duration_seconds: z.number(),
  has_audio: z.boolean(),
  ai_follow_up_question: z.string(),
  submitted_at: z.string(),
  is_follow_up: z.boolean().optional(),
  followup_number: z.number().optional(),
  follow_up_limit_reached: z.boolean().optional()
});
export type CandidateVoiceResponseItem = z.infer<typeof CandidateVoiceResponseItemSchema>;

export const CandidateVoiceQuestionsPayloadSchema = z.object({
  enabled: z.boolean(),
  voice_viva_depth: VoiceVivaDepthSchema.optional(),
  voice_viva_max_followups: z.number().optional(),
  questions: z.array(CandidateVoiceQuestionSchema),
  responses: z.array(CandidateVoiceResponseItemSchema)
});
export type CandidateVoiceQuestionsPayload = z.infer<typeof CandidateVoiceQuestionsPayloadSchema>;

export const CandidateVoiceSubmitResponseSchema = z.object({
  response_id: z.string(),
  question_index: z.number(),
  transcript: z.string(),
  has_audio: z.boolean(),
  duration_seconds: z.number(),
  ai_follow_up_question: z.string(),
  answered_count: z.number(),
  total_questions: z.number(),
  is_follow_up: z.boolean().optional(),
  followup_number: z.number().optional(),
  follow_up_limit_reached: z.boolean().optional(),
  followups_remaining: z.number().optional()
});
export type CandidateVoiceSubmitResponse = z.infer<typeof CandidateVoiceSubmitResponseSchema>;

export const BriefingPhaseSchema = z.enum(["GREETING", "BRIEFING", "QA", "COMPLETED"]);
export type BriefingPhase = z.infer<typeof BriefingPhaseSchema>;

export const WorkspaceTabHintSchema = z.enum(["problem", "instructions", "voice"]);
export type WorkspaceTabHint = z.infer<typeof WorkspaceTabHintSchema>;

export interface BriefingTurnMessage {
  role: "host" | "candidate";
  text: string;
}

export const BriefingTurnResponseSchema = z.object({
  spoken_text: z.string(),
  display_text: z.string(),
  next_phase: BriefingPhaseSchema,
  time_warning: z.boolean().default(false),
  briefing_remaining_seconds: z.number(),
  turns_remaining: z.number(),
  should_open_tab: WorkspaceTabHintSchema.nullable().optional().default(null),
  engine: z.string().default("fast_host")
});
export type BriefingTurnResponse = z.infer<typeof BriefingTurnResponseSchema>;
