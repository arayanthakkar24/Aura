import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { ApprovalPreviewCard, formatRemainingSeconds } from '../components/ApprovalPreviewCard';
import { AuraCore, type AuraCoreState } from '../components/AuraCore';
import { buildAssistantMessage, buildUserMessage, truncatePreview } from '../lib/chatState';
import { createAuraClient } from '../lib/ipc';
import { HudOrb, mapVoiceStateToCore } from '../windows/hud/hud';
import { App, formatProviderBadge } from '../windows/main/App';

describe('Aura ULTRON-inspired holographic command center', () => {
  it('renders the full-bleed holographic layout, panels, and navigation', () => {
    const html = renderToStaticMarkup(<App />);
    expect(html).toContain('AURA');
    expect(html).toContain('Core');
    expect(html).toContain('History');
    expect(html).toContain('Memory');
    expect(html).toContain('Voice');
    expect(html).toContain('Tools');
    expect(html).toContain('Auto');
    expect(html).toContain('Privacy');
    expect(html).toContain('Settings');
    expect(html).toContain('Transcript');
    expect(html).toContain('Security Matrix');
    expect(html).toContain('Quick Directives');
    expect(html).toContain('Session Activity');
    expect(html).toContain('Transmit');
    expect(html).toContain('aura-core-cloud');
    expect(html).toContain('aura-core-nucleus');
    expect(html).toContain('aura-waveform');
    // Must never claim SQLCipher active before verified backend response
    expect(html).toContain('DB Not Active');
    expect(html).not.toContain('SQLCipher AES-256');
  });

  it('renders all 7 distinct 3D Aura Core states', () => {
    const states: AuraCoreState[] = [
      'idle',
      'listening',
      'thinking',
      'processing',
      'speaking',
      'error',
      'offline',
    ];
    for (const s of states) {
      const html = renderToStaticMarkup(<AuraCore state={s} size={320} />);
      expect(html).toContain(`data-state="${s}"`);
      expect(html).toContain('aura-core-rings');
      expect(html).toContain('aura-core-cloud');
      expect(html).toContain('aura-core-nucleus');
    }
  });

  it('renders the satellite floating HUD with 3D Core', () => {
    const html = renderToStaticMarkup(<HudOrb />);
    expect(html).toContain('hud-shell');
    expect(html).toContain('hud-orb-btn');
    expect(html).toContain('aura-core-cloud');
    expect(html).toContain('idle');
  });
});

describe('Aura typed IPC client', () => {
  it('dispatches chat submission and returns assistant response', async () => {
    const mockInvoke = vi.fn().mockResolvedValue({
      conversation_id: 'c1',
      message_id: 'm2',
      reply: "Hello! I'm Aura, your local personal assistant. How can I help you?",
      provider: 'mock',
      pending_approval_ids: [],
    });
    const client = createAuraClient(mockInvoke);
    const res = await client.sendChat('c1', 'Hello Aura');
    expect(mockInvoke).toHaveBeenCalledWith('aura_chat', {
      conversationId: 'c1',
      message: 'Hello Aura',
    });
    const assistantMsg = buildAssistantMessage(res);
    expect(assistantMsg.role).toBe('assistant');
    expect(assistantMsg.content).toContain("Hello! I'm Aura");
  });

  it('propagates backend errors cleanly without swallowing them', async () => {
    const mockInvoke = vi.fn().mockRejectedValue(new Error('Backend closed connection without sending an HTTP response'));
    const client = createAuraClient(mockInvoke);
    await expect(client.sendHudChat('hud-quick', 'test')).rejects.toThrow(
      'Backend closed connection',
    );
  });

  it('builds user messages and truncates HUD previews safely', () => {
    const msg = buildUserMessage('c1', 'Hello');
    expect(msg.role).toBe('user');
    expect(msg.conversation_id).toBe('c1');
    expect(truncatePreview('a'.repeat(150), 20)).toBe(`${'a'.repeat(17)}...`);
  });

  it('dispatches tool proposal, approval decision, and audit list IPC calls', async () => {
    const mockInvoke = vi.fn().mockResolvedValue({ ok: true });
    const client = createAuraClient(mockInvoke);

    await client.listTools();
    expect(mockInvoke).toHaveBeenCalledWith('aura_list_tools');

    await client.proposeTool('aura.create_sandbox_file', { relative_path: 'a.txt', content: 'hi' }, 'c1');
    expect(mockInvoke).toHaveBeenCalledWith('aura_propose_tool', {
      toolName: 'aura.create_sandbox_file',
      arguments: { relative_path: 'a.txt', content: 'hi' },
      conversationId: 'c1',
    });

    await client.decideApproval('prop-1', 'approve', 'a'.repeat(64));
    expect(mockInvoke).toHaveBeenCalledWith('aura_decide_approval', {
      approvalId: 'prop-1',
      decision: 'approve',
      actionHash: 'a'.repeat(64),
    });

    await client.listAuditEvents(25);
    expect(mockInvoke).toHaveBeenCalledWith('aura_list_audit_events', { limit: 25 });

    await client.sendChatStream('c1', 'Hello', 'req-1');
    expect(mockInvoke).toHaveBeenCalledWith('aura_chat_stream', {
      conversationId: 'c1',
      message: 'Hello',
      requestId: 'req-1',
    });

    await client.cancelChat('req-1');
    expect(mockInvoke).toHaveBeenCalledWith('aura_cancel_chat', { requestId: 'req-1' });
  });
});

describe('Prompt 7 honest provider status badges', () => {
  const base = {
    status: 'ok' as const,
    provider: 'ollama',
    local_mode: true,
    persistence_mode: 'sqlite' as const,
    encryption_decision: 'sqlcipher' as const,
    cloud_enabled: false as const,
    telemetry_enabled: false as const,
    allow_shell_exec: false as const,
    model_name: 'qwen3:1.7b',
    model_loaded: false,
    fallback_active: false,
    provider_detail: '',
  };

  it('displays exact honest provider states', () => {
    expect(formatProviderBadge(null, false).label).toBe('Offline');
    expect(formatProviderBadge({ ...base, provider_state: 'ollama_connected' }, false).label).toContain('Ollama Connected');
    expect(formatProviderBadge({ ...base, provider_state: 'model_loaded', model_loaded: true }, false).label).toContain('Model Loaded');
    expect(formatProviderBadge({ ...base, provider_state: 'ollama_connected' }, true).label).toContain('Generating');
    expect(formatProviderBadge({ ...base, provider_state: 'model_unavailable' }, false).label).toBe('Model Unavailable');
    expect(formatProviderBadge({ ...base, provider: 'mock', provider_state: 'offline', fallback_active: true }, false).label).toContain('Mock Fallback');
  });
});

describe('Prompt 8 Stage 2 Voice Foundation IPC & HUD state mapping', () => {
  it('maps voice states honestly to AuraCore states', () => {
    expect(mapVoiceStateToCore('muted')).toBe('idle');
    expect(mapVoiceStateToCore('listening')).toBe('listening');
    expect(mapVoiceStateToCore('speech_detected')).toBe('listening');
    expect(mapVoiceStateToCore('processing')).toBe('processing');
    expect(mapVoiceStateToCore('error')).toBe('error');
  });

  it('dispatches voice IPC commands cleanly without bypassing security', async () => {
    const mockInvoke = vi.fn().mockResolvedValue({ state: 'muted' });
    const client = createAuraClient(mockInvoke);
    await client.getVoiceStatus();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_status');
    await client.listVoiceDevices();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_devices');
    await client.startVoicePtt();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_ptt_start');
    await client.stopVoicePtt();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_ptt_stop');
    await client.muteVoice();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_mute');
    await client.stopVoice();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_stop');
    await client.speakSapiEnglish('Hello');
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_sapi_speak', { text: 'Hello', voiceName: null });

    await client.getSttStatus();
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_status');
    await client.setSttLanguage('hi');
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_set_language', { language: 'hi' });
    await client.startSttPtt();
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_start');
    await client.pushSttChunk([0.1, -0.1], 16000);
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_chunk', { samples: [0.1, -0.1], sampleRate: 16000 });
    await client.finishStt('en');
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_finish', { language: 'en' });
    await client.clearStt();
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_clear');
    await client.cancelStt();
    expect(mockInvoke).toHaveBeenCalledWith('aura_stt_cancel');
    expect(mapVoiceStateToCore('transcribing')).toBe('processing');
  });

  it('exposes global Push-to-Talk mic button in Main Chat while keeping HUD approval-free', () => {
    const mainHtml = renderToStaticMarkup(<App />);
    expect(mainHtml).toContain('Start Push-to-Talk voice input');
    expect(mainHtml).not.toContain('ACTIVE (PTT)');

    const hudHtml = renderToStaticMarkup(<HudOrb />);
    expect(hudHtml).not.toContain('Approve');
    expect(hudHtml).not.toContain('approval-card');
  });

  it('dispatches TTS, voice conversation barge-in, and wake-word IPC calls and maps all 8 HUD states', async () => {
    const mockInvoke = vi.fn().mockResolvedValue({ ok: true });
    const client = createAuraClient(mockInvoke);

    await client.getTtsStatus();
    expect(mockInvoke).toHaveBeenCalledWith('aura_tts_status');
    await client.updateTtsPreferences({
      engine: 'sapi',
      voice: 'Microsoft Zira Desktop',
      speed: 1.2,
      volume: 0.8,
      auto_speak: false,
    });
    expect(mockInvoke).toHaveBeenCalledWith('aura_tts_preferences', {
      prefs: {
        engine: 'sapi',
        voice: 'Microsoft Zira Desktop',
        speed: 1.2,
        volume: 0.8,
        auto_speak: false,
      },
    });
    await client.speakTts('Hi', 'Microsoft Zira Desktop', 1.0, 0.9);
    expect(mockInvoke).toHaveBeenCalledWith('aura_tts_speak', {
      text: 'Hi',
      voice: 'Microsoft Zira Desktop',
      speed: 1.0,
      volume: 0.9,
    });
    await client.stopTts();
    expect(mockInvoke).toHaveBeenCalledWith('aura_tts_stop');
    await client.interruptVoiceConversation();
    expect(mockInvoke).toHaveBeenCalledWith('aura_voice_conv_interrupt');
    await client.getWakeWordStatus();
    expect(mockInvoke).toHaveBeenCalledWith('aura_wake_status');
    await client.disableWakeWord();
    expect(mockInvoke).toHaveBeenCalledWith('aura_wake_disable');

    expect(mapVoiceStateToCore('idle')).toBe('idle');
    expect(mapVoiceStateToCore('muted')).toBe('idle');
    expect(mapVoiceStateToCore('listening')).toBe('listening');
    expect(mapVoiceStateToCore('speech_detected')).toBe('listening');
    expect(mapVoiceStateToCore('transcribing')).toBe('processing');
    expect(mapVoiceStateToCore('thinking')).toBe('thinking');
    expect(mapVoiceStateToCore('speaking')).toBe('speaking');
    expect(mapVoiceStateToCore('error')).toBe('error');
  });
});

describe('Prompt 6 Approval Preview & HUD boundary', () => {
  it('renders all required approval preview details with Approve/Reject buttons', () => {
    const nowMs = Date.parse('2026-12-28T00:00:00.000Z');
    const expiresAt = '2026-12-28T00:00:45.000Z';
    const html = renderToStaticMarkup(
      <ApprovalPreviewCard
        preview={{
          approval_id: 'apr-1',
          tool_name: 'aura.create_sandbox_file',
          summary: 'Create a new file inside Aura sandbox.',
          target: 'A:\\AuraData\\sandbox\\note.txt',
          parameters: { relative_path: 'note.txt', content: '[REDACTED]' },
          expected_effect: 'Creates note.txt inside sandbox.',
          reversibility: 'Reversible (new file only)',
          potential_consequences: 'Writes up to 16 KB into sandbox.',
          risk_tier: 2,
          action_hash: 'b'.repeat(64),
          expires_at: expiresAt,
          requires_main_window: true,
        }}
        nowMs={nowMs}
        onDecide={() => {}}
      />,
    );
    expect(html).toContain('aura.create_sandbox_file');
    expect(html).toContain('Tier 2');
    expect(html).toContain('A:\\AuraData\\sandbox\\note.txt');
    expect(html).toContain('Reversible (new file only)');
    expect(html).toContain('Writes up to 16 KB into sandbox.');
    expect(html).toContain('Main Window Only');
    expect(html).toContain('45s');
    expect(html).toContain('Approve');
    expect(html).toContain('Reject');
    expect(formatRemainingSeconds('2026-12-27T23:59:50.000Z', nowMs)).toBe(0);
  });

  it('never renders Tier 2/3 Approve buttons in the floating HUD window', () => {
    const hudHtml = renderToStaticMarkup(<HudOrb />);
    expect(hudHtml).not.toContain('Approve');
    expect(hudHtml).not.toContain('approval-card');
  });
});
