import { invoke } from '@tauri-apps/api/core';
import type {
  ApprovalDecisionResponse,
  AuditListResponse,
  ChatCancelResponse,
  ChatResponse,
  ConversationHistoryResponse,
  ConversationListResponse,
  ConversationSummary,
  PendingApprovalsResponse,
  SapiSpeakResponse,
  SettingsSummaryResponse,
  SttChunkResponse,
  SttLanguage,
  SttStatusResponse,
  SttTranscribeResponse,
  SystemStatusResponse,
  ToolListResponse,
  ToolProposalResponse,
  TtsPreferences,
  TtsStatusResponse,
  VoiceConversationStatus,
  VoiceDeviceListResponse,
  VoiceStatusResponse,
  WakeWordStatusResponse,
} from '../types';

export type InvokeFn = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

export function createAuraClient(invoker: InvokeFn = invoke) {
  return {
    getStatus: () => invoker<SystemStatusResponse>('aura_status'),
    sendChat: (conversationId: string, message: string) =>
      invoker<ChatResponse>('aura_chat', {
        conversationId,
        message,
      }),
    sendChatStream: (conversationId: string, message: string, requestId: string) =>
      invoker<void>('aura_chat_stream', {
        conversationId,
        message,
        requestId,
      }),
    cancelChat: (requestId: string) =>
      invoker<ChatCancelResponse>('aura_cancel_chat', {
        requestId,
      }),
    sendHudChat: (conversationId: string, message: string) =>
      invoker<ChatResponse>('aura_hud_chat', {
        conversationId,
        message,
      }),
    listConversations: () => invoker<ConversationListResponse>('aura_list_conversations'),
    createConversation: (title = '') =>
      invoker<ConversationSummary>('aura_create_conversation', { title }),
    getMessages: (conversationId: string) =>
      invoker<ConversationHistoryResponse>('aura_get_messages', { conversationId }),
    searchConversations: (query: string) =>
      invoker<ConversationListResponse>('aura_search_conversations', { query }),
    getSettings: () => invoker<SettingsSummaryResponse>('aura_get_settings'),
    listTools: () => invoker<ToolListResponse>('aura_list_tools'),
    proposeTool: (
      toolName: string,
      args: Record<string, unknown> = {},
      conversationId: string | null = null,
    ) =>
      invoker<ToolProposalResponse>('aura_propose_tool', {
        toolName,
        arguments: args,
        conversationId,
      }),
    listPendingApprovals: () => invoker<PendingApprovalsResponse>('aura_pending_approvals'),
    decideApproval: (approvalId: string, decision: 'approve' | 'deny', actionHash: string) =>
      invoker<ApprovalDecisionResponse>('aura_decide_approval', {
        approvalId,
        decision,
        actionHash,
      }),
    listAuditEvents: (limit = 50) => invoker<AuditListResponse>('aura_list_audit_events', { limit }),
    getVoiceStatus: () => invoker<VoiceStatusResponse>('aura_voice_status'),
    listVoiceDevices: () => invoker<VoiceDeviceListResponse>('aura_voice_devices'),
    selectVoiceInput: (deviceId: string) =>
      invoker<VoiceStatusResponse>('aura_voice_select_input', { deviceId }),
    startVoicePtt: () => invoker<VoiceStatusResponse>('aura_voice_ptt_start'),
    stopVoicePtt: () => invoker<VoiceStatusResponse>('aura_voice_ptt_stop'),
    muteVoice: () => invoker<VoiceStatusResponse>('aura_voice_mute'),
    stopVoice: () => invoker<VoiceStatusResponse>('aura_voice_stop'),
    speakSapiEnglish: (text: string, voiceName: string | null = null) =>
      invoker<SapiSpeakResponse>('aura_voice_sapi_speak', { text, voiceName }),
    stopSapi: () => invoker<VoiceStatusResponse>('aura_voice_sapi_stop'),
    getSttStatus: () => invoker<SttStatusResponse>('aura_stt_status'),
    setSttLanguage: (language: SttLanguage) =>
      invoker<SttStatusResponse>('aura_stt_set_language', { language }),
    startSttPtt: () => invoker<SttStatusResponse>('aura_stt_start'),
    pushSttChunk: (samples: number[], sampleRate = 16000) =>
      invoker<SttChunkResponse>('aura_stt_chunk', { samples, sampleRate }),
    finishStt: (language: SttLanguage | null = null) =>
      invoker<SttTranscribeResponse>('aura_stt_finish', { language }),
    clearStt: () => invoker<SttStatusResponse>('aura_stt_clear'),
    cancelStt: () => invoker<SttStatusResponse>('aura_stt_cancel'),
    getTtsStatus: () => invoker<TtsStatusResponse>('aura_tts_status'),
    updateTtsPreferences: (prefs: TtsPreferences) =>
      invoker<TtsStatusResponse>('aura_tts_preferences', { prefs }),
    speakTts: (text: string, voice: string | null = null, speed: number | null = null, volume: number | null = null) =>
      invoker<TtsStatusResponse>('aura_tts_speak', { text, voice, speed, volume }),
    stopTts: () => invoker<TtsStatusResponse>('aura_tts_stop'),
    getVoiceConversationStatus: () =>
      invoker<VoiceConversationStatus>('aura_voice_conv_status'),
    interruptVoiceConversation: () =>
      invoker<VoiceConversationStatus>('aura_voice_conv_interrupt'),
    getWakeWordStatus: () => invoker<WakeWordStatusResponse>('aura_wake_status'),
    configureWakeWord: (enabled: boolean, phrase = 'HEY AURA', threshold = 0.25) =>
      invoker<WakeWordStatusResponse>('aura_wake_configure', { enabled, phrase, threshold }),
    disableWakeWord: () => invoker<WakeWordStatusResponse>('aura_wake_disable'),
    focusMainWindow: () => invoker<void>('aura_focus_main'),
    toggleHudWindow: () => invoker<boolean>('aura_toggle_hud'),
  };
}

export const auraClient = createAuraClient();
