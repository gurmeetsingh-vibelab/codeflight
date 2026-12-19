import {
  AssessmentDeleteResponse,
  AssessmentItem,
  AssessmentPolicyUpdatePayload,
  AssessmentRestartResponse,
  AssessmentStopResponse,
  OrganizerReport,
  PlatformAgentConfig,
  PlatformAgentUpdatePayload,
  SessionDeleteResponse,
  SessionLifecycleResponse,
  StageClearResponse,
  StageInitResponse,
  StageInjectResponse,
  StagePreviewResponse,
  StageUploadResponse,
  SubmissionRow,
  TaskType,
  WorkspaceFilesResponse
} from "../types/organizer";
import {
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

export async function listPlatformAgents(): Promise<PlatformAgentConfig[]> {
  const res = await apiFetch<{ agents: unknown[] }>("/api/v1/organizer/agents");
  return res.agents.map((a) => PlatformAgentConfigSchema.parse(a));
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
  return PlatformAgentConfigSchema.parse(res.agent);
}

export async function resetPlatformAgents(): Promise<PlatformAgentConfig[]> {
  const res = await apiFetch<{ agents: unknown[] }>("/api/v1/organizer/agents/reset", {
    method: "POST"
  });
  return res.agents.map((a) => PlatformAgentConfigSchema.parse(a));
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

export async function getAssessmentStagePreview(
  assessmentId: string
): Promise<StagePreviewResponse> {
  return apiFetch<StagePreviewResponse>(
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

export type OrganizerAgentMode = "chat" | "agent";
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
  ticket?: IncidentTicket | null;
  ground_truth?: GroundTruthIncident | null;
  problem_statement_md?: string | null;
  message: OrganizerAgentMessage;
  tree: FileNode[];
}

export async function getWorkspaceAgentHistory(
  assessmentId: string
): Promise<OrganizerAgentMessage[]> {
  const res = await apiFetch<{ messages: OrganizerAgentMessage[] }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/history`
  );
  return res.messages ?? [];
}

export async function clearWorkspaceAgentHistory(assessmentId: string): Promise<void> {
  await apiFetch<{ cleared: boolean }>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/history`,
    { method: "DELETE" }
  );
}

export async function chatWithWorkspaceAgent(
  assessmentId: string,
  payload: { message: string; mode: OrganizerAgentMode; model?: string }
): Promise<OrganizerAgentChatResponse> {
  return apiFetch<OrganizerAgentChatResponse>(
    `/api/v1/organizer/assessments/${encodeURIComponent(assessmentId)}/agent/chat`,
    {
      method: "POST",
      body: JSON.stringify(payload)
    }
  );
}
