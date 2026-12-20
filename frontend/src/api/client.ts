import {
  BriefingPhase,
  BriefingTurnMessage,
  BriefingTurnResponse,
  BriefingTurnResponseSchema,
  CandidateVoiceQuestion,
  CandidateVoiceQuestionsPayload,
  CandidateVoiceQuestionsPayloadSchema,
  CandidateVoiceResponseItem,
  CandidateVoiceSubmitResponse,
  CandidateVoiceSubmitResponseSchema,
  FileNode,
  FileRenameResponse,
  FileRenameResponseSchema,
  IncidentTicket,
  IncidentTicketSchema,
  JuryVerdict,
  JuryVerdictSchema,
  OperatingMode,
  RepoSourceType,
  RoleTrack,
  SandboxGeminiInfo,
  SandboxGeminiInfoSchema,
  ScreenObserveResponse,
  ScreenObserveResponseSchema,
  SessionConfig,
  SessionConfigSchema,
  VoiceVivaDepth,
  WorkspaceTabHint
} from "../types/schemas";

export type {
  BriefingPhase,
  BriefingTurnMessage,
  BriefingTurnResponse,
  CandidateVoiceQuestion,
  CandidateVoiceQuestionsPayload,
  CandidateVoiceResponseItem,
  CandidateVoiceSubmitResponse,
  FileRenameResponse,
  SandboxGeminiInfo,
  ScreenObserveResponse,
  VoiceVivaDepth,
  WorkspaceTabHint
};

const API_BASE = "";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init
  });
  if (!res.ok) {
    const rawText = await res.text();
    if (res.status === 501 || rawText.includes("<!DOCTYPE HTML>")) {
      throw new Error(
        `Backend API returned HTTP ${res.status}. Make sure the CodeFlight FastAPI server (uvicorn app.main:app) is running on the configured port.`
      );
    }
    throw new Error(`HTTP ${res.status}: ${rawText}`);
  }
  return (await res.json()) as T;
}

async function requestFormData<T>(
  url: string,
  formData: FormData,
  signal?: AbortSignal
): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    method: "POST",
    body: formData,
    signal
  });
  if (!res.ok) {
    const rawText = await res.text();
    if (res.status === 501 || rawText.includes("<!DOCTYPE HTML>")) {
      throw new Error(
        `Backend API returned HTTP ${res.status}. Make sure the CodeFlight FastAPI server (uvicorn app.main:app) is running on the configured port.`
      );
    }
    throw new Error(`HTTP ${res.status}: ${rawText}`);
  }
  return (await res.json()) as T;
}

export async function createSession(params: {
  role_track: RoleTrack;
  mode: OperatingMode;
  repo_source_type: RepoSourceType;
  repo_source_ref: string;
  time_limit_minutes?: number | null;
  ai_prompt_budget?: number | null;
  candidate_chat_instructions?: string;
  candidate_chat_skills?: string[];
  candidate_gemini_model?: string;
  allow_direct_coding_agent?: boolean;
  sandbox_gemini_api_enabled?: boolean;
}): Promise<{ session: SessionConfig; incident_ticket: IncidentTicket }> {
  const raw = await requestJson<{ session: unknown; incident_ticket: unknown }>(
    "/api/v1/sessions",
    { method: "POST", body: JSON.stringify(params) }
  );
  return {
    session: SessionConfigSchema.parse(raw.session),
    incident_ticket: IncidentTicketSchema.parse(raw.incident_ticket)
  };
}

export async function listFiles(sessionId: string): Promise<FileNode[]> {
  const raw = await requestJson<{ tree: FileNode[] }>(
    `/api/v1/sessions/${sessionId}/files`
  );
  return raw.tree;
}

export async function readFile(
  sessionId: string,
  path: string
): Promise<{ path: string; content: string }> {
  return requestJson(`/api/v1/sessions/${sessionId}/files/content?path=${encodeURIComponent(path)}`);
}

export async function writeFile(
  sessionId: string,
  path: string,
  content: string
): Promise<{ path: string; lines_added: number; lines_removed: number }> {
  return requestJson(`/api/v1/sessions/${sessionId}/files/content`, {
    method: "PUT",
    body: JSON.stringify({ path, content })
  });
}

export async function createFolder(
  sessionId: string,
  path: string
): Promise<{ path: string; created?: boolean }> {
  return requestJson(`/api/v1/sessions/${sessionId}/files/folder`, {
    method: "POST",
    body: JSON.stringify({ path })
  });
}

export async function renameFile(
  sessionId: string,
  oldPath: string,
  newPath: string
): Promise<FileRenameResponse> {
  const raw = await requestJson<unknown>(`/api/v1/sessions/${sessionId}/files/rename`, {
    method: "POST",
    body: JSON.stringify({ old_path: oldPath, new_path: newPath })
  });
  return FileRenameResponseSchema.parse(raw);
}

export async function deleteFile(
  sessionId: string,
  path: string
): Promise<{ path?: string; deleted?: boolean | string }> {
  return requestJson(
    `/api/v1/sessions/${sessionId}/files/content?path=${encodeURIComponent(path)}`,
    { method: "DELETE" }
  );
}

export async function getSandboxInfo(sessionId: string): Promise<SandboxGeminiInfo> {
  const raw = await requestJson<unknown>(`/api/v1/sessions/${sessionId}/sandbox/info`);
  return SandboxGeminiInfoSchema.parse(raw);
}

export async function getDiff(
  sessionId: string
): Promise<{ unified_diff: string; files_changed: string[]; lines_added?: number; lines_removed?: number }> {
  return requestJson(`/api/v1/sessions/${sessionId}/diff`);
}

export async function submitHypothesis(
  sessionId: string,
  hypothesisText: string,
  suspectedFiles: string[]
): Promise<{ event_id: string; recorded_at: string }> {
  return requestJson(`/api/v1/sessions/${sessionId}/hypothesis`, {
    method: "POST",
    body: JSON.stringify({
      hypothesis_text: hypothesisText,
      suspected_files: suspectedFiles,
      supporting_evidence: []
    })
  });
}

export interface ToolTraceItem {
  tool: string;
  args: string;
  status: "ok" | "error";
  result_summary: string;
}

export interface ProposedDiffItem {
  path: string;
  unified_diff: string;
  new_content: string;
}

export interface HarnessResponseData {
  prompt_id: string;
  mode: "chat" | "agent";
  response_markdown: string;
  thoughts: string[];
  tool_trace: ToolTraceItem[];
  proposed_diffs: ProposedDiffItem[];
  remaining_prompts: number | null;
}

export interface HarnessHistoryTurn {
  turn_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  cancelled?: boolean;
}

export async function getHarnessHistory(
  sessionId: string,
  signal?: AbortSignal
): Promise<HarnessHistoryTurn[]> {
  const raw = await requestJson<{ turns: HarnessHistoryTurn[] }>(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/harness/history`,
    { signal }
  );
  return raw.turns ?? [];
}

export async function promptHarness(
  sessionId: string,
  payload: {
    prompt_text: string;
    mode: "chat" | "agent";
    referenced_files: string[];
    run_tests_tool?: boolean;
  },
  signal?: AbortSignal
): Promise<HarnessResponseData> {
  return requestJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/harness/prompt`, {
    method: "POST",
    body: JSON.stringify(payload),
    signal
  });
}

export async function applyHarnessDiff(
  sessionId: string,
  promptId: string,
  reviewedBeforeApply: boolean
): Promise<{ applied_files: string[]; event_id: string }> {
  return requestJson(`/api/v1/sessions/${sessionId}/harness/apply-diff`, {
    method: "POST",
    body: JSON.stringify({
      prompt_id: promptId,
      reviewed_before_apply: reviewedBeforeApply
    })
  });
}

export async function requestHint(
  sessionId: string,
  level: 1 | 2 | 3,
  question?: string
): Promise<{ hint_level: number; socratic_guidance: string; guiding_questions: string[] }> {
  return requestJson(`/api/v1/sessions/${sessionId}/coach/hint`, {
    method: "POST",
    body: JSON.stringify({ level, question })
  });
}

export async function getObserverLog(
  sessionId: string
): Promise<{ observer_feedback: string[]; events: Array<{ seq: number; event_type: string }> }> {
  return requestJson(`/api/v1/sessions/${sessionId}/coach/observer-log`);
}

export async function submitSession(sessionId: string): Promise<{ verdict_id: string }> {
  return requestJson(`/api/v1/sessions/${sessionId}/submit`, { method: "POST" });
}

export async function getVerdict(sessionId: string): Promise<JuryVerdict> {
  const raw = await requestJson<unknown>(`/api/v1/sessions/${sessionId}/verdict`);
  return JuryVerdictSchema.parse(raw);
}

export async function sendScreenObservation(
  sessionId: string,
  payload: {
    frame?: Blob | null;
    source: "SCREEN_CAPTURE" | "VISIBILITY_EVENT" | "WORKSPACE_SNAPSHOT";
    active_file?: string | null;
    visibility_state?: string | null;
    note?: string | null;
  }
): Promise<ScreenObserveResponse> {
  const formData = new FormData();
  formData.append("source", payload.source);
  if (payload.active_file != null) {
    formData.append("active_file", payload.active_file);
  }
  if (payload.visibility_state != null) {
    formData.append("visibility_state", payload.visibility_state);
  }
  if (payload.note != null) {
    formData.append("note", payload.note);
  }
  if (payload.frame) {
    formData.append("frame", payload.frame, "screen.jpg");
  }

  const raw = await requestFormData<unknown>(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/screen/observe`,
    formData
  );
  return ScreenObserveResponseSchema.parse(raw);
}

export async function getVoiceVivaQuestions(
  sessionId: string
): Promise<CandidateVoiceQuestionsPayload> {
  const raw = await requestJson<unknown>(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/voice/questions`
  );
  return CandidateVoiceQuestionsPayloadSchema.parse(raw);
}

export async function submitVoiceVivaResponse(
  sessionId: string,
  payload: {
    question_index: number;
    question_text: string;
    transcript_hint: string;
    duration_seconds: number;
    audio?: Blob | null;
    audio_filename?: string;
    is_follow_up?: boolean;
  }
): Promise<CandidateVoiceSubmitResponse> {
  const formData = new FormData();
  formData.append("question_index", String(payload.question_index));
  formData.append("question_text", payload.question_text);
  formData.append("transcript_hint", payload.transcript_hint);
  formData.append("duration_seconds", String(payload.duration_seconds));
  formData.append("is_follow_up", payload.is_follow_up ? "true" : "false");

  if (payload.audio) {
    const inferredExt = payload.audio.type.includes("mp4")
      ? "m4a"
      : payload.audio.type.includes("ogg")
      ? "ogg"
      : payload.audio.type.includes("wav")
      ? "wav"
      : "webm";
    const filename = payload.audio_filename || `voice-response.${inferredExt}`;
    formData.append("audio", payload.audio, filename);
  }

  const raw = await requestFormData<unknown>(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/voice/responses`,
    formData
  );
  return CandidateVoiceSubmitResponseSchema.parse(raw);
}

export async function sendVoiceBriefingTurn(
  sessionId: string,
  payload: {
    phase: BriefingPhase;
    candidate_message: string;
    elapsed_seconds: number;
    qa_turns_used: number;
    history: BriefingTurnMessage[];
  }
): Promise<BriefingTurnResponse> {
  const raw = await requestJson<unknown>(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/voice/briefing/turn`,
    {
      method: "POST",
      body: JSON.stringify(payload)
    }
  );
  return BriefingTurnResponseSchema.parse(raw);
}
