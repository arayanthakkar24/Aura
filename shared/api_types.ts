// Aura shared TypeScript API contracts.
// Mirrors shared/contracts.json and services/backend/app/api/schemas.py.
// Do NOT put secret keys, tokens, or credentials in shared frontend types.

export type RiskTier = 0 | 1 | 2 | 3;

export type WindowSurface = 'main' | 'hud';

export type MessageRole = 'user' | 'assistant' | 'system';

export interface HealthResponse {
  status: 'ok';
}

export type ProviderState =
  | 'ollama_connected'
  | 'model_loaded'
  | 'generating'
  | 'offline'
  | 'model_unavailable'
  | 'mock_active';

export interface SystemStatusResponse {
  status: 'ok';
  provider: string;
  provider_state: ProviderState;
  model_name: string | null;
  model_loaded: boolean;
  fallback_active: boolean;
  provider_detail: string;
  local_mode: boolean;
  persistence_mode: 'ephemeral-memory' | 'sqlite';
  encryption_decision: 'pending-D1' | 'sqlcipher' | 'os-protected';
  cloud_enabled: false;
  telemetry_enabled: false;
  allow_shell_exec: false;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface CreateConversationRequest {
  title?: string;
}

export interface MessageRecord {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  provider: string;
  created_at: string;
}

export interface ConversationListResponse {
  conversations: ConversationSummary[];
}

export interface ConversationHistoryResponse {
  conversation: ConversationSummary;
  messages: MessageRecord[];
}

export interface ChatRequest {
  conversation_id: string;
  message: string;
  surface?: WindowSurface;
  request_id?: string | null;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  reply: string;
  provider: string;
  pending_approval_ids: string[];
  tool_proposals?: ToolProposalResponse[];
}

export interface ChatCancelResponse {
  request_id: string;
  cancelled: boolean;
}

export interface ChatStreamEvent {
  request_id: string;
  type: 'start' | 'token' | 'tool_proposal' | 'done' | 'cancelled' | 'error';
  token?: string;
  conversation_id?: string;
  message_id?: string;
  reply?: string;
  provider?: string;
  pending_approval_ids?: string[];
  tool_proposal?: ToolProposalResponse;
  error?: string;
}

export interface SettingsSummaryResponse {
  provider: string;
  data_dir_planned: string;
  persistence_mode: string;
  encryption_decision: string;
  cloud_enabled: boolean;
  telemetry_enabled: boolean;
  allow_shell_exec: boolean;
  loopback_only: boolean;
  auth_required: boolean;
}

export interface ToolDescriptor {
  tool_id: string;
  description: string;
  risk_tier: RiskTier;
  allowed_params: string[];
  input_schema: Record<string, unknown>;
  reversibility: string;
  available: boolean;
  blocked_by_policy: boolean;
}

export interface ToolListResponse {
  tools: ToolDescriptor[];
}

export interface ToolProposalRequest {
  tool_name: string;
  arguments: Record<string, unknown>;
  conversation_id?: string | null;
  surface?: WindowSurface;
}

export interface ApprovalPreview {
  approval_id: string;
  tool_name: string;
  summary: string;
  target: string;
  parameters: Record<string, unknown>;
  expected_effect: string;
  reversibility: string;
  potential_consequences: string;
  risk_tier: RiskTier;
  action_hash: string;
  expires_at: string;
  requires_main_window: boolean;
}

export interface ToolProposalResponse {
  status: 'executed' | 'pending_approval' | 'blocked';
  tool_name: string;
  risk_tier: RiskTier;
  action_hash: string;
  result: Record<string, unknown> | null;
  approval_preview: ApprovalPreview | null;
  reason: string | null;
}

export interface PendingApprovalsResponse {
  approvals: ApprovalPreview[];
}

export interface ApprovalDecisionRequest {
  approval_id: string;
  decision: 'approve' | 'deny';
  action_hash: string;
  surface: WindowSurface;
}

export interface ApprovalDecisionResponse {
  approval_id: string;
  status: 'executed' | 'rejected' | 'expired' | 'failed';
  tool_name: string;
  risk_tier: RiskTier;
  ticket_id: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface AuditEventRecord {
  id: number;
  ts: string;
  event_type: string;
  tool_name: string | null;
  risk_tier: number | null;
  action_hash: string | null;
  ticket_id: string | null;
  decision: string | null;
  result_status: string;
  metadata: Record<string, unknown>;
}

export interface AuditListResponse {
  events: AuditEventRecord[];
}

export interface HardwareStatus {
  total_ram_gb: number;
  available_ram_gb: number;
  free_disk_a_gb: number | null;
  free_disk_c_gb: number | null;
  has_nvidia_cuda: boolean;
  recommended_model_tier: '1b-3b-cpu' | '4b-7b-conditional' | 'mock-only';
}

export type VoiceState =
  | 'disabled'
  | 'muted'
  | 'listening'
  | 'speech_detected'
  | 'silence_detected'
  | 'processing'
  | 'error';

export type MicConsentStatus = 'allow' | 'deny' | 'unknown';

export interface AudioInputDevice {
  id: string;
  name: string;
  sample_rate: number;
  channels: number;
  available: boolean;
}

export interface AudioOutputDevice {
  id: string;
  name: string;
  available: boolean;
}

export interface VoiceSession {
  session_id: string;
  state: VoiceState;
  input_device_id: string | null;
  started_at: string;
  chunks_processed: number;
  speech_detected: boolean;
}

export interface VoiceStatusResponse {
  state: VoiceState;
  voice_enabled: boolean;
  microphone_muted: boolean;
  wake_word_enabled: false;
  audio_recording_enabled: false;
  stt_available: false;
  tts_engine: 'windows_sapi_en_only' | 'unavailable';
  mic_consent: MicConsentStatus;
  selected_input_device: string | null;
  selected_output_device: string | null;
  vad_model_present: boolean;
  vad_loaded: boolean;
  sapi_voices: string[];
  active_session: VoiceSession | null;
  error: string | null;
}

export interface VoiceDeviceListResponse {
  inputs: AudioInputDevice[];
  outputs: AudioOutputDevice[];
  mic_consent: MicConsentStatus;
}

export interface SapiSpeakResponse {
  started: boolean;
  voice_name: string;
  engine: 'windows_sapi_en_only';
}

export type SttLanguage = 'auto' | 'en' | 'hi';

export type SttUiState =
  | 'muted'
  | 'listening'
  | 'speech_detected'
  | 'transcribing'
  | 'completed'
  | 'error';

export interface SttStatusResponse {
  state: SttUiState;
  model_name: string;
  model_present: boolean;
  model_loaded: boolean;
  quantized_int8: boolean;
  language: SttLanguage;
  buffered_seconds: number;
  speech_detected: boolean;
  last_transcript: string;
  last_detected_language: string;
  last_inference_ms: number;
  error: string | null;
}

export interface SttChunkResponse {
  state: SttUiState;
  speech_detected: boolean;
  buffered_seconds: number;
  preview: string;
}

export interface SttTranscribeResponse {
  state: SttUiState;
  text: string;
  language: string;
  duration_seconds: number;
  inference_ms: number;
}

export type TtsEngineChoice = 'auto' | 'kokoro' | 'sapi';

export interface TtsPreferences {
  engine: TtsEngineChoice;
  voice: string;
  speed: number;
  volume: number;
  auto_speak: boolean;
}

export interface TtsStatusResponse {
  engine_selected: TtsEngineChoice;
  active_engine: 'kokoro' | 'windows_sapi_en_only' | 'unavailable';
  kokoro_model_present: boolean;
  kokoro_loaded: boolean;
  speaking: boolean;
  paused: boolean;
  hindi_tts_available: boolean;
  queue_depth: number;
  preferences: TtsPreferences;
  available_voices: string[];
  error: string | null;
}

export interface VoiceConversationStatus {
  session_id: string | null;
  state: 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking' | 'interrupted' | 'error';
  auto_speak: boolean;
  last_error: string | null;
}

export interface WakeWordStatusResponse {
  enabled: boolean;
  model_present: boolean;
  model_loaded: boolean;
  phrase: string;
  threshold: number;
  min_free_ram_gb: number;
  error: string | null;
}
