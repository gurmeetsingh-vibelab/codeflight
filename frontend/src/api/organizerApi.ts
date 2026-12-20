import { z } from "zod";
import {
  AssessmentDeleteResponse,
  AssessmentItem,
  AssessmentPolicyUpdatePayload,
  AssessmentRestartResponse,
  AssessmentStopResponse,
  OrganizerReport,
  PlatformAgentCategory,
  PlatformAgentConfig,
  PlatformAgentUpdatePayload,
  ScoringGuidelinesPayload,
  ScoringRubricConfig,
  ScreenObservationSummary,
  SessionDeleteResponse,
  SessionLifecycleResponse,
  StageClearResponse,
  StageInitResponse,
  StageInjectResponse,
  StagePreviewResponse,
  StageUploadResponse,
  SubmissionRow,
  TaskType,
  VoiceVivaDepth,
  VoiceVivaSummary,
  WorkspaceFilesResponse
} from "../types/organizer";
import {
  DifficultyLevel,
  FileNode,
  GroundTruthIncident,
  IncidentTicket,
  IncidentTicketSchema,
  PlatformAgentConfigSchema,
  RepoSourceType,
  RoleTrack,
  SessionConfig,
  SessionConfigSchema
} from "../types/schemas";

export type { PlatformAgentCategory };

const OrganizerPlatformAgentCategorySchema = z.enum([
  "scenario",
  "observer",
  "interviewer",
  "judge",
  "reviewer",
  "synthesizer"
]);

const OrganizerPlatformAgentConfigSchema = PlatformAgentConfigSchema.extend({
  category: OrganizerPlatformAgentCategorySchema
});

const ScreenFocusStateSchema = z.enum([
  "ON_TASK",
  "DOCUMENTATION",
  "OFF_TASK",
  "EXTERNAL_AI_DETECTED",
  "IDLE"
]);

const ScreenFrameObservationSchema = z.object({
  observation_id: z.string(),
  session_id: z.string(),
  captured_at: z.string(),
  source: z.string(),
  active_file: z.string().nullable().optional().default(null),
  focus_state: ScreenFocusStateSchema,
  activity_summary: z.string(),
  workspace_comprehension_signal: z.string().optional().default(""),
  integrity_flags: z.array(z.string()).optional().default([]),
  confidence: z.number().optional().default(0),
  has_frame_image: z.boolean().optional().default(false),
  frame_filename: z.string().nullable().optional().default(null),
  engine: z.string().optional().default("")
});

const ScreenObservationSummarySchema = z.object({
  total_observations: z.number(),
  frame_count: z.number(),
  on_task_pct: z.number(),
  off_task_count: z.number(),
  integrity_flag_count: z.number(),
  focus_breakdown: z.record(z.number()).optional().default({}),
  narrative_summary: z.string().optional().default(""),
  observations: z.array(ScreenFrameObservationSchema).optional().default([])
});

const VoiceRubricScoresSchema = z.object({
  code_comprehension_score: z.number(),
  root_cause_clarity_score: z.number(),
  architecture_depth_score: z.number(),
  communication_clarity_score: z.number(),
  overall_score: z.number()
});

const VoiceResponseRecordSchema = z.object({
  response_id: z.string(),
  session_id: z.string(),
  question_index: z.number(),
  question_text: z.string(),
  submitted_at: z.string(),
  duration_seconds: z.number(),
  has_audio: z.boolean().optional().default(false),
  audio_filename: z.string().nullable().optional().default(null),
  audio_mime_type: z.string().nullable().optional().default(null),
  transcript: z.string().optional().default(""),
  scores: VoiceRubricScoresSchema,
  strengths: z.array(z.string()).optional().default([]),
  gaps_and_followups: z.array(z.string()).optional().default([]),
  ai_follow_up_question: z.string().optional().default(""),
  is_follow_up: z.boolean().optional().default(false),
  followup_number: z.number().optional().default(0),
  follow_up_limit_reached: z.boolean().optional().default(false),
  calibration_level: z.string().optional().default(""),
  engine: z.string().optional().default("")
});

const VoiceVivaSummarySchema = z.object({
  total_questions: z.number(),
  answered_count: z.number(),
  avg_overall_score: z.number().nullable(),
  avg_code_comprehension: z.number().nullable(),
  avg_root_cause_clarity: z.number().nullable(),
  avg_architecture_depth: z.number().nullable(),
  avg_communication_clarity: z.number().nullable(),
  voice_viva_depth: z.string().optional().default("STANDARD"),
  voice_viva_max_followups: z.number().optional().default(1),
  calibration_label: z.string().optional().default(""),
  executive_summary: z.string().optional().default(""),
  responses: z.array(VoiceResponseRecordSchema).optional().default([])
});

const EvaluationContextSchema = z.enum(["UNIVERSITY_EXAM", "INDUSTRY_HIRING"]);

const ScoringRubricConfigSchema = z.object({
  preset_id: z.string().default("auto"),
  evaluation_context: EvaluationContextSchema.default("INDUSTRY_HIRING"),
  weight_patch_and_tests: z.number(),
  weight_root_cause: z.number(),
  weight_ai_collab: z.number(),
  weight_voice_viva: z.number().default(0),
  voice_viva_separate_score: z.boolean().default(true),
  pass_threshold: z.number(),
  require_must_pass_tests: z.boolean().default(true)
});

const ScoringPresetDefinitionSchema = z.object({
  preset_id: z.string(),
  label: z.string(),
  evaluation_context: EvaluationContextSchema,
  target_levels: z.array(z.string()).default([]),
  description: z.string().default(""),
  rubric: ScoringRubricConfigSchema,
  expectations: z.array(z.string()).default([])
});

const ScoringGuidelinesPayloadSchema = z.object({
  overview: z.string(),
  anti_inflation_rules: z.array(z.string()).default([]),
  presets: z.array(ScoringPresetDefinitionSchema).default([]),
  role_modifiers: z
    .array(
      z.object({
        role_track: z.string(),
        label: z.string(),
        focus_summary: z.string(),
        weight_emphasis: z.string()
      })
    )
    .default([]),
  voice_viva_guidelines: z.object({
    overview: z.string().default(""),
    dimensions: z
      .array(
        z.object({
          name: z.string(),
          description: z.string()
        })
      )
      .default([]),
    depth_modes: z
      .array(
        z.object({
          mode: z.string(),
          label: z.string(),
          recommended_max_followups: z.number(),
          description: z.string()
        })
      )
      .default([]),
    separation_policy: z.string().default("")
  }),
  academic_bands: z
    .array(
      z.object({
        band: z.string(),
        rule: z.string()
      })
    )
    .default([]),
  hiring_bands: z
    .array(
      z.object({
        band: z.string(),
        rule: z.string()
      })
    )
    .default([])
});

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init
  });
  if (!res.ok) {
    const raw = await res.text();
    if (res.status === 501 || raw.includes("<!DOCTYPE HTML>")) {
      throw new Error(
        `Backend API returned HTTP ${res.status}. Verify CodeFlight FastAPI is running on the configured port.`
      );
    }
    throw new Error(`HTTP ${res.status}: ${raw}`);
  }
  return (await res.json()) as T;
}

export interface CreateAssessmentPayload {
  title: string;
  organization_name: string;
  role_track: RoleTrack;
  task_type: TaskType;
  difficulty?: DifficultyLevel;
  repo_source_type: RepoSourceType;
  repo_source_ref: string;
  time_limit_minutes: number;
  ai_harness_enabled: boolean;
  sandbox_gemini_api_enabled: boolean;
  candidate_chat_instructions: string;
  candidate_chat_skill_md?: string;
  candidate_chat_skills?: string[];
  candidate_gemini_model: string;
  candidate_api_key?: string | null;
  allow_direct_coding_agent: boolean;
  ai_prompt_budget: number | null;
  problem_statement_md?: string;
  assessment_guidelines_md?: string;
  custom_instructions?: string;
  screen_observer_enabled?: boolean;
  screen_capture_interval_seconds?: number;
  voice_viva_enabled?: boolean;
  voice_viva_questions?: string[];
  voice_viva_depth?: VoiceVivaDepth;
  voice_viva_max_followups?: number;
  scoring_rubric?: ScoringRubricConfig | null;
}

export async function createAssessment(
  payload: CreateAssessmentPayload
): Promise<AssessmentItem> {
  const res = await apiFetch<{ assessment: AssessmentItem }>("/api/v1/organizer/assessments", {
    method: "POST",
    body: JSON.stringify(payload)
  });
  return res.assessment;
}

export async function updateAssessmentPolicy(
  assessmentId: string,
  payload: AssessmentPolicyUpdatePayload
): Promise<AssessmentItem> {
  const res = await apiFetch<{ assessment: AssessmentItem }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload)
    }
  );
  return res.assessment;
}

export async function listAssessments(): Promise<AssessmentItem[]> {
  const res = await apiFetch<{ assessments: AssessmentItem[] }>("/api/v1/organizer/assessments");
  return res.assessments;
}

export async function stopAssessment(assessmentId: string): Promise<AssessmentStopResponse> {
  return apiFetch<AssessmentStopResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stop`,
    { method: "POST" }
  );
}

export async function restartAssessment(
  assessmentId: string,
  timeLimitMinutes: number,
  reopenStoppedSessions = true
): Promise<AssessmentRestartResponse> {
  return apiFetch<AssessmentRestartResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/restart`,
    {
      method: "POST",
      body: JSON.stringify({
        time_limit_minutes: timeLimitMinutes,
        reopen_stopped_sessions: reopenStoppedSessions
      })
    }
  );
}

export async function deleteAssessment(
  assessmentId: string,
  cascadeSessions = true
): Promise<AssessmentDeleteResponse> {
  return apiFetch<AssessmentDeleteResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}?cascade_sessions=${
      cascadeSessions ? "true" : "false"
    }`,
    { method: "DELETE" }
  );
}

export async function stopSession(sessionId: string): Promise<SessionLifecycleResponse> {
  const raw = await apiFetch<{ session: unknown }>(
    `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}/stop`,
    { method: "POST" }
  );
  return { session: SessionConfigSchema.parse(raw.session) };
}

export async function restartSession(
  sessionId: string,
  timeLimitMinutes: number
): Promise<SessionLifecycleResponse> {
  const raw = await apiFetch<{ session: unknown }>(
    `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}/restart`,
    {
      method: "POST",
      body: JSON.stringify({ time_limit_minutes: timeLimitMinutes })
    }
  );
  return { session: SessionConfigSchema.parse(raw.session) };
}

export async function deleteSession(sessionId: string): Promise<SessionDeleteResponse> {
  return apiFetch<SessionDeleteResponse>(
    `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}`,
    { method: "DELETE" }
  );
}

export async function joinAssessment(
  inviteCode: string,
  candidateName: string,
  candidateEmail: string
): Promise<{
  session: SessionConfig;
  incident_ticket: IncidentTicket;
  assessment: AssessmentItem;
}> {
  const raw = await apiFetch<{
    session: unknown;
    incident_ticket: unknown;
    assessment: AssessmentItem;
  }>(`/api/v1/organizer/assessments/${encodeURIComponent(inviteCode.trim())}/join`, {
    method: "POST",
    body: JSON.stringify({
      candidate_name: candidateName,
      candidate_email: candidateEmail
    })
  });
  return {
    session: SessionConfigSchema.parse(raw.session),
    incident_ticket: IncidentTicketSchema.parse(raw.incident_ticket),
    assessment: raw.assessment
  };
}

export async function listSubmissions(): Promise<SubmissionRow[]> {
  const res = await apiFetch<{ submissions: SubmissionRow[] }>("/api/v1/organizer/submissions");
  return res.submissions;
}

export async function getOrganizerReport(sessionId: string): Promise<OrganizerReport> {
  return apiFetch<OrganizerReport>(`/api/v1/organizer/sessions/${sessionId}/report`);
}

export function exportGovernanceReportUrl(sessionId: string): string {
  return `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}/report/export`;
}

export async function getScreenObservations(
  sessionId: string
): Promise<ScreenObservationSummary> {
  const raw = await apiFetch<unknown>(
    `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}/screen/observations`
  );
  return ScreenObservationSummarySchema.parse(raw);
}

export function screenFrameImageUrl(sessionId: string, observationId: string): string {
  return `/api/v1/organizer/sessions/${encodeURIComponent(
    sessionId
  )}/screen/frames/${encodeURIComponent(observationId)}`;
}

export async function getVoiceVivaSummary(sessionId: string): Promise<VoiceVivaSummary> {
  const raw = await apiFetch<unknown>(
    `/api/v1/organizer/sessions/${encodeURIComponent(sessionId)}/voice/summary`
  );
  return VoiceVivaSummarySchema.parse(raw);
}

export async function getScoringGuidelines(): Promise<ScoringGuidelinesPayload> {
  const raw = await apiFetch<unknown>("/api/v1/organizer/scoring-guidelines");
  return ScoringGuidelinesPayloadSchema.parse(raw);
}

export function voiceResponseAudioUrl(sessionId: string, responseId: string): string {
  return `/api/v1/organizer/sessions/${encodeURIComponent(
    sessionId
  )}/voice/${encodeURIComponent(responseId)}/audio`;
}

export async function listPlatformAgents(): Promise<PlatformAgentConfig[]> {
  const res = await apiFetch<{ agents: unknown[] }>("/api/v1/organizer/agents");
  return res.agents.map((a) => OrganizerPlatformAgentConfigSchema.parse(a));
}

export async function updatePlatformAgent(
  agentId: string,
  payload: PlatformAgentUpdatePayload
): Promise<PlatformAgentConfig> {
  const res = await apiFetch<{ agent: unknown }>(
    `/api/v1/organizer/agents/${encodeURIComponent(agentId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload)
    }
  );
  return OrganizerPlatformAgentConfigSchema.parse(res.agent);
}

export async function resetPlatformAgents(): Promise<PlatformAgentConfig[]> {
  const res = await apiFetch<{ agents: unknown[] }>("/api/v1/organizer/agents/reset", {
    method: "POST"
  });
  return res.agents.map((a) => OrganizerPlatformAgentConfigSchema.parse(a));
}

// ---------------------------------------------------------------------------
// Organizer Workspace Studio APIs
// ---------------------------------------------------------------------------

const IGNORED_UPLOAD_SEGMENTS = new Set([
  ".git",
  "node_modules",
  "__pycache__",
  ".venv",
  "venv",
  ".pytest_cache",
  ".mypy_cache",
  ".ruff_cache",
  ".DS_Store",
  "__MACOSX"
]);

export interface PreparedUploadFile {
  file: File;
  relativePath: string;
}

/**
 * Filter ignored VCS/build artifacts and strip any single common top-level wrapper
 * folder when uploading a local directory via webkitdirectory so the preview and
 * upload cleanly represent the project root.
 */
export function prepareProjectUploadFiles(fileList: FileList | File[]): PreparedUploadFile[] {
  const rawFiles = Array.from(fileList);
  if (rawFiles.length === 0) return [];

  // Single .zip archive upload
  if (rawFiles.length === 1 && rawFiles[0].name.toLowerCase().endsWith(".zip")) {
    return [{ file: rawFiles[0], relativePath: rawFiles[0].name }];
  }

  const candidates: Array<{ file: File; segments: string[] }> = [];
  for (const file of rawFiles) {
    const rawRel = (
      (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name
    )
      .replace(/\\/g, "/")
      .replace(/^\/+/, "");
    const segments = rawRel.split("/").filter((seg) => Boolean(seg) && seg !== ".");
    if (segments.length === 0) continue;
    if (segments.some((seg) => IGNORED_UPLOAD_SEGMENTS.has(seg))) continue;
    candidates.push({ file, segments });
  }

  if (candidates.length === 0) return [];

  // Strip a single common top-level wrapper folder if every file shares it
  // (e.g. "my-repo/app.py" & "my-repo/src/utils.py" -> "app.py" & "src/utils.py")
  const firstRoot = candidates[0].segments[0];
  const hasSharedRoot =
    candidates.every((c) => c.segments.length >= 2 && c.segments[0] === firstRoot);

  return candidates.map(({ file, segments }) => ({
    file,
    relativePath: (hasSharedRoot ? segments.slice(1) : segments).join("/")
  }));
}

export async function initAssessmentStage(assessmentId: string): Promise<StageInitResponse> {
  return apiFetch<StageInitResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stage/init`,
    { method: "POST" }
  );
}

export async function uploadAssessmentStage(
  assessmentId: string,
  preparedFiles: PreparedUploadFile[]
): Promise<StageUploadResponse> {
  const formData = new FormData();
  for (const item of preparedFiles) {
    formData.append("files", item.file, item.file.name);
    formData.append("relative_paths", item.relativePath);
  }

  const res = await fetch(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stage/upload`,
    {
      method: "POST",
      body: formData
    }
  );
  if (!res.ok) {
    const raw = await res.text();
    if (res.status === 501 || raw.includes("<!DOCTYPE HTML>")) {
      throw new Error(
        `Backend API returned HTTP ${res.status}. Verify CodeFlight FastAPI is running on the configured port.`
      );
    }
    throw new Error(`HTTP ${res.status}: ${raw}`);
  }
  return (await res.json()) as StageUploadResponse;
}

export async function listAssessmentWorkspaceFiles(
  assessmentId: string
): Promise<WorkspaceFilesResponse> {
  return apiFetch<WorkspaceFilesResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/workspace/files`
  );
}

export async function readAssessmentWorkspaceFile(
  assessmentId: string,
  path: string
): Promise<{ path: string; content: string }> {
  return apiFetch<{ path: string; content: string }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(
      assessmentId
    )}/workspace/files/content?path=${encodeURIComponent(path)}`
  );
}

export async function writeAssessmentWorkspaceFile(
  assessmentId: string,
  path: string,
  content: string
): Promise<{ path: string; saved?: boolean }> {
  return apiFetch<{ path: string; saved?: boolean }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/workspace/files/content`,
    {
      method: "PUT",
      body: JSON.stringify({ path, content })
    }
  );
}

export async function createAssessmentWorkspaceFolder(
  assessmentId: string,
  path: string
): Promise<{ path: string; created?: boolean }> {
  return apiFetch<{ path: string; created?: boolean }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/workspace/files/folder`,
    {
      method: "POST",
      body: JSON.stringify({ path })
    }
  );
}

export async function deleteAssessmentWorkspaceFile(
  assessmentId: string,
  path: string
): Promise<{ path?: string; deleted?: boolean }> {
  return apiFetch<{ path?: string; deleted?: boolean }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(
      assessmentId
    )}/workspace/files/content?path=${encodeURIComponent(path)}`,
    { method: "DELETE" }
  );
}

export async function injectAssessmentScenario(
  assessmentId: string,
  injectionInstructions?: string
): Promise<StageInjectResponse> {
  return apiFetch<StageInjectResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stage/inject`,
    {
      method: "POST",
      body: JSON.stringify({
        injection_instructions: injectionInstructions?.trim() || ""
      })
    }
  );
}

export interface ProficiencyRubricLevel {
  level: string;
  score_range: string;
  signals: string[];
}

export interface FileChangeSummary {
  path: string;
  change_type: "created" | "modified" | "deleted";
  lines_added: number;
  lines_removed: number;
  purpose_summary: string;
}

export interface AssessmentDossier {
  title: string;
  executive_overview: string;
  what_was_built_or_injected: string;
  candidate_problem_statement_md: string;
  how_candidate_is_evaluated: string;
  proficiency_rubric: ProficiencyRubricLevel[];
  reference_solution_walkthrough: string;
  hidden_tests_explained: string[];
  modified_files_summary: FileChangeSummary[];
  updated_at: string;
}

export interface AssessmentStagePreview extends StagePreviewResponse {
  dossier?: AssessmentDossier | null;
}

export async function getAssessmentStagePreview(
  assessmentId: string
): Promise<AssessmentStagePreview> {
  return apiFetch<AssessmentStagePreview>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stage/preview`
  );
}

export async function clearAssessmentStage(assessmentId: string): Promise<StageClearResponse> {
  return apiFetch<StageClearResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/stage`,
    { method: "DELETE" }
  );
}

export interface OrganizerAiStatus {
  mode: "live" | "partial" | "offline_fallback";
  live_gemini_chat: boolean;
  live_adk_jury: boolean;
  live_antigravity_sdk: boolean;
  gemini_key_configured: boolean;
  antigravity_key_configured: boolean;
  sdk_installed: {
    google_genai: boolean;
    google_adk: boolean;
    google_antigravity: boolean;
  };
  default_model: string;
  env_file_detected: boolean;
}

export async function getOrganizerAiStatus(): Promise<OrganizerAiStatus> {
  return apiFetch<OrganizerAiStatus>("/api/v1/organizer/ai-status");
}

export interface SupportedLanguageInfo {
  id: string;
  name: string;
  category: string;
  extensions: string[];
  monaco_language: string;
  test_runners: string[];
  default_test_command: string;
  runtime_available: boolean;
  detected_binaries: string[];
  notes: string;
}

export interface SupportedLanguagesResponse {
  total: number;
  available_count: number;
  languages: SupportedLanguageInfo[];
}

export async function getSupportedLanguages(): Promise<SupportedLanguagesResponse> {
  return apiFetch<SupportedLanguagesResponse>("/api/v1/organizer/languages");
}

export type OrganizerAgentMode = "chat" | "agent";
export type OrganizerTaskMode =
  | "auto"
  | "build"
  | "debug_fix"
  | "inject_scenario"
  | "review_refactor";

export interface AvailableModelItem {
  id: string;
  label: string;
  tier: string;
}

export interface AvailableModelsResponse {
  source: string;
  models: AvailableModelItem[];
  recommended_coding: string;
  recommended_chat: string;
}

export async function listAvailableModels(): Promise<AvailableModelsResponse> {
  return apiFetch<AvailableModelsResponse>("/api/v1/organizer/models");
}
export type AgentEngineKind = "antigravity_sdk" | "gemini_agent_loop" | "deterministic_fallback";

export interface AgentStepCitation {
  step_index: number;
  action: string;
  tool_name: string;
  summary: string;
  target_path?: string | null;
  status: "done" | "error" | "info";
  lines_added: number;
  lines_removed: number;
  detail?: string | null;
  timestamp: string;
}

export interface OrganizerAgentMessage {
  message_id: string;
  role: "user" | "assistant";
  mode: OrganizerAgentMode;
  content: string;
  engine?: AgentEngineKind | null;
  model?: string | null;
  steps: AgentStepCitation[];
  files_changed: string[];
  scenario_updated: boolean;
  cancelled?: boolean;
  created_at: string;
}

export interface OrganizerAgentChatResponse {
  reply_markdown: string;
  mode: OrganizerAgentMode;
  engine: AgentEngineKind;
  model: string;
  steps: AgentStepCitation[];
  files_changed: string[];
  diff_text: string;
  staged_ready: boolean;
  scenario_injected: boolean;
  cancelled?: boolean;
  ticket?: IncidentTicket | null;
  ground_truth?: GroundTruthIncident | null;
  problem_statement_md?: string | null;
  dossier?: AssessmentDossier | null;
  context_metrics?: ContextMetrics | null;
  message: OrganizerAgentMessage;
  tree: FileNode[];
}

export interface WorkspaceGuardrails {
  enforce_no_syntax_errors: boolean;
  enforce_hidden_test_isolation: boolean;
  enforce_natural_language_brief: boolean;
  custom_rules: string[];
}

export interface ContextMetrics {
  estimated_context_tokens: number;
  context_budget_tokens: number;
  context_utilization_pct: number;
  recent_turns_in_window: number;
  archived_turns: number;
  active_files_count: number;
  repo_files_count: number;
}

export interface WorkspaceMemoryState {
  rolling_summary: string;
  pinned_decisions: string[];
  active_files_context: string[];
  architecture_notes: string[];
  open_issues: string[];
  scenario_state_summary: string;
  compaction_count: number;
  guardrails: WorkspaceGuardrails;
  total_turns_archived: number;
  updated_at: string;
}

export interface WorkspaceMemoryUpdatePayload {
  rolling_summary?: string;
  pinned_decisions?: string[];
  architecture_notes?: string[];
  open_issues?: string[];
  guardrails?: WorkspaceGuardrails;
}

export async function getWorkspaceAgentHistory(
  assessmentId: string,
  signal?: AbortSignal
): Promise<OrganizerAgentMessage[]> {
  const res = await apiFetch<{ messages: OrganizerAgentMessage[] }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/history`,
    { signal }
  );
  return res.messages ?? [];
}

export async function clearWorkspaceAgentHistory(assessmentId: string): Promise<void> {
  await apiFetch<{ cleared: boolean }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/history`,
    { method: "DELETE" }
  );
}

export type AgentStreamEvent =
  | { type: "status"; message: string }
  | { type: "step"; step: AgentStepCitation }
  | { type: "delta"; text: string }
  | { type: "complete"; payload: OrganizerAgentChatResponse }
  | { type: "cancelled"; payload: OrganizerAgentChatResponse }
  | { type: "error"; detail: string };

export interface StreamWorkspaceAgentCallbacks {
  onStatus?: (msg: string) => void;
  onStep?: (step: AgentStepCitation) => void;
  onDelta?: (text: string) => void;
}

export async function chatWithWorkspaceAgent(
  assessmentId: string,
  payload: {
    message: string;
    mode: OrganizerAgentMode;
    task_mode?: OrganizerTaskMode;
    model?: string;
    run_id?: string;
    active_editor_file?: string | null;
  },
  signal?: AbortSignal
): Promise<OrganizerAgentChatResponse> {
  return apiFetch<OrganizerAgentChatResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/chat`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal
    }
  );
}

export async function streamChatWithWorkspaceAgent(
  assessmentId: string,
  payload: {
    message: string;
    mode: OrganizerAgentMode;
    task_mode?: OrganizerTaskMode;
    model?: string;
    run_id?: string;
    active_editor_file?: string | null;
  },
  callbacks: StreamWorkspaceAgentCallbacks = {},
  signal?: AbortSignal
): Promise<OrganizerAgentChatResponse> {
  const res = await fetch(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/chat/stream`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream"
      },
      body: JSON.stringify(payload),
      signal
    }
  );

  if (!res.ok) {
    const raw = await res.text();
    if (res.status === 501 || raw.includes("<!DOCTYPE HTML>")) {
      throw new Error(
        `Backend API returned HTTP ${res.status}. Verify CodeFlight FastAPI is running on the configured port.`
      );
    }
    throw new Error(`HTTP ${res.status}: ${raw}`);
  }

  if (!res.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finalPayload: OrganizerAgentChatResponse | null = null;
  let completed = false;

  const processLine = (rawLine: string) => {
    const line = rawLine.endsWith("\r") ? rawLine.slice(0, -1) : rawLine;
    if (!line || line.startsWith(":") || !line.startsWith("data:")) {
      return;
    }
    const jsonStr = line.slice(5).trim();
    if (!jsonStr || jsonStr === "[DONE]") {
      return;
    }

    let event: AgentStreamEvent;
    try {
      event = JSON.parse(jsonStr) as AgentStreamEvent;
    } catch {
      return;
    }

    switch (event.type) {
      case "status":
        callbacks.onStatus?.(event.message);
        break;
      case "step":
        callbacks.onStep?.(event.step);
        break;
      case "delta":
        callbacks.onDelta?.(event.text);
        break;
      case "complete":
      case "cancelled":
        finalPayload = event.payload;
        break;
      case "error":
        throw new Error(event.detail || "Workspace Agent streaming failed.");
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (value) {
        buffer += decoder.decode(value, { stream: !done });
      }
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        processLine(line);
      }

      if (done) {
        buffer += decoder.decode();
        if (buffer.trim()) {
          for (const tailLine of buffer.split("\n")) {
            processLine(tailLine);
          }
        }
        break;
      }
    }
    completed = true;
  } finally {
    if (!completed) {
      await reader.cancel().catch(() => undefined);
    }
    try {
      reader.releaseLock();
    } catch {
      // Lock already released
    }
  }

  if (!finalPayload) {
    throw new Error("Workspace Agent stream closed before returning a final response.");
  }

  return finalPayload;
}

export async function cancelWorkspaceAgentRun(
  assessmentId: string,
  runId?: string
): Promise<{ cancelled: boolean; assessment_id?: string }> {
  return apiFetch<{ cancelled: boolean; assessment_id?: string }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/cancel`,
    {
      method: "POST",
      body: JSON.stringify(runId ? { run_id: runId } : {})
    }
  );
}

export async function getWorkspaceAgentMemory(
  assessmentId: string,
  signal?: AbortSignal
): Promise<{ memory: WorkspaceMemoryState; metrics?: ContextMetrics }> {
  return apiFetch<{ memory: WorkspaceMemoryState; metrics?: ContextMetrics }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/memory`,
    { signal }
  );
}

export async function updateWorkspaceAgentMemory(
  assessmentId: string,
  payload: WorkspaceMemoryUpdatePayload
): Promise<{ memory: WorkspaceMemoryState; metrics?: ContextMetrics }> {
  return apiFetch<{ memory: WorkspaceMemoryState; metrics?: ContextMetrics }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/memory`,
    {
      method: "PUT",
      body: JSON.stringify(payload)
    }
  );
}

export async function resetWorkspaceAgentMemory(
  assessmentId: string
): Promise<{ reset?: boolean; memory: WorkspaceMemoryState; metrics?: ContextMetrics }> {
  return apiFetch<{ reset?: boolean; memory: WorkspaceMemoryState; metrics?: ContextMetrics }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/memory`,
    { method: "DELETE" }
  );
}
