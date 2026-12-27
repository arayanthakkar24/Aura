import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from 'react';
import { listen } from '@tauri-apps/api/event';
import { ApprovalPreviewCard } from '../../components/ApprovalPreviewCard';
import { AudioWaveform } from '../../components/AudioWaveform';
import { AuraCore, type AuraCoreState } from '../../components/AuraCore';
import { AuraLogo } from '../../components/AuraLogo';
import {
  buildAssistantMessage,
  buildUserMessage,
  formatTimeLabel,
} from '../../lib/chatState';
import { auraClient } from '../../lib/ipc';
import { type MicCaptureHandle, startMicCapture } from '../../lib/micCapture';
import type {
  ApprovalPreview,
  AuditEventRecord,
  ChatStreamEvent,
  ConversationSummary,
  MessageRecord,
  SettingsSummaryResponse,
  SttLanguage,
  SttStatusResponse,
  SystemStatusResponse,
  ToolDescriptor,
  TtsEngineChoice,
  TtsStatusResponse,
  VoiceDeviceListResponse,
  VoiceStatusResponse,
  WakeWordStatusResponse,
} from '../../types';
import './main.css';

export function formatProviderBadge(
  status: SystemStatusResponse | null,
  isSending: boolean,
): { label: string; tone: 'ok' | 'cyan' | 'warn' | 'err' } {
  if (!status) return { label: 'Offline', tone: 'warn' };
  if (isSending || status.provider_state === 'generating') {
    const model = status.model_name ? ` · ${status.model_name}` : '';
    return { label: `Generating${model}`, tone: 'cyan' };
  }
  if (status.provider_state === 'model_unavailable') {
    return { label: 'Model Unavailable', tone: 'err' };
  }
  if (status.fallback_active) {
    return { label: 'Offline · Mock Fallback', tone: 'warn' };
  }
  if (status.provider_state === 'offline') {
    return { label: 'Offline', tone: 'err' };
  }
  if (status.provider_state === 'model_loaded') {
    return {
      label: `Model Loaded${status.model_name ? ` · ${status.model_name}` : ''}`,
      tone: 'ok',
    };
  }
  if (status.provider_state === 'ollama_connected') {
    return {
      label: `Ollama Connected${status.model_name ? ` · ${status.model_name}` : ''}`,
      tone: 'cyan',
    };
  }
  return { label: 'Local · MOCK', tone: 'cyan' };
}

type DrawerView =
  | null
  | 'history'
  | 'memory'
  | 'voice'
  | 'tools'
  | 'automation'
  | 'privacy'
  | 'settings';

interface ActivityEntry {
  id: string;
  label: string;
  time: string;
}

const QUICK_DIRECTIVES = [
  'Hello Aura',
  'Tell me about my privacy',
  'What is your current status?',
  'How can you help me?',
];

const NAV_ITEMS: Array<{ id: Exclude<DrawerView, null>; label: string }> = [
  { id: 'history', label: 'History' },
  { id: 'memory', label: 'Memory' },
  { id: 'voice', label: 'Voice' },
  { id: 'tools', label: 'Tools' },
  { id: 'automation', label: 'Auto' },
  { id: 'privacy', label: 'Privacy' },
  { id: 'settings', label: 'Settings' },
];

export function App() {
  const [drawer, setDrawer] = useState<DrawerView>(null);
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [settings, setSettings] = useState<SettingsSummaryResponse | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string>('session-default');
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [voicePreview, setVoicePreview] = useState(false);
  const [previewState] = useState<AuraCoreState>('idle');
  const [activity, setActivity] = useState<ActivityEntry[]>([]);
  const [clock, setClock] = useState<{ time: string; date: string }>({ time: '--:--:--', date: '' });
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [tools, setTools] = useState<ToolDescriptor[]>([]);
  const [pendingApprovals, setPendingApprovals] = useState<ApprovalPreview[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);
  const [toolBusy, setToolBusy] = useState(false);
  const [toolFeedback, setToolFeedback] = useState<string | null>(null);
  const [sandboxFileName, setSandboxFileName] = useState('aura_note.txt');
  const [sandboxContent, setSandboxContent] = useState('Created safely with Aura Tier 2 approval.');
  const [streamingReply, setStreamingReply] = useState('');
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(null);
  const [voiceDevices, setVoiceDevices] = useState<VoiceDeviceListResponse | null>(null);
  const [voiceFeedback, setVoiceFeedback] = useState<string | null>(null);
  const [sttStatus, setSttStatus] = useState<SttStatusResponse | null>(null);
  const [sttPreview, setSttPreview] = useState('');
  const [sttTranscript, setSttTranscript] = useState('');
  const [ttsStatus, setTtsStatus] = useState<TtsStatusResponse | null>(null);
  const [wakeStatus, setWakeStatus] = useState<WakeWordStatusResponse | null>(null);
  const micHandleRef = useRef<MicCaptureHandle | null>(null);
  const activeReqRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  function logLocal(label: string) {
    const time = new Date().toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
    setActivity((prev) => [{ id: `${Date.now()}-${prev.length}`, label, time }, ...prev].slice(0, 6));
  }

  useEffect(() => {
    const tick = () => {
      const now = new Date();
      setNowMs(now.getTime());
      setClock({
        time: now.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        date: now.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }),
      });
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    void loadInitial();
  }, []);

  useEffect(() => {
    const onKeyDown = (ev: globalThis.KeyboardEvent) => {
      if (ev.key === 'Escape' && drawer !== null) {
        setDrawer(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawer]);

  useEffect(() => {
    if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) {
      return;
    }
    let unlisten: (() => void) | null = null;
    let mounted = true;
    void listen<ChatStreamEvent>('aura://chat-stream', (event) => {
      const ev = event.payload;
      if (!ev || ev.request_id !== activeReqRef.current) return;
      if (ev.type === 'token' && ev.token) {
        setStreamingReply((prev) => prev + ev.token);
      } else if (ev.type === 'tool_proposal') {
        void refreshGovernance();
        if (ev.tool_proposal?.status === 'pending_approval') {
          setDrawer('automation');
        }
      } else if (ev.type === 'done' && ev.conversation_id && ev.message_id && ev.reply !== undefined) {
        setStreamingReply('');
        activeReqRef.current = null;
        setIsSending(false);
        setMessages((prev) => [
          ...prev,
          buildAssistantMessage({
            conversation_id: ev.conversation_id!,
            message_id: ev.message_id!,
            reply: ev.reply!,
            provider: ev.provider ?? 'ollama',
            pending_approval_ids: ev.pending_approval_ids ?? [],
          }),
        ]);
        void refreshConversations();
        void refreshGovernance();
        logLocal(`Reply (${ev.provider ?? 'local'})`);
      } else if (ev.type === 'cancelled') {
        setStreamingReply('');
        activeReqRef.current = null;
        setIsSending(false);
        logLocal('Generation cancelled');
      } else if (ev.type === 'error') {
        setStreamingReply('');
        activeReqRef.current = null;
        setIsSending(false);
        setError(ev.error ?? 'Generation failed.');
        logLocal('Generation error');
      }
    }).then((fn) => {
      if (mounted) {
        unlisten = fn;
      } else {
        fn();
      }
    });
    return () => {
      mounted = false;
      if (unlisten) unlisten();
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, streamingReply, isSending]);

  async function refreshGovernance() {
    try {
      const [toolRes, pendingRes, auditRes, vStat, vDevs, sStat, tStat, wStat] = await Promise.all([
        auraClient.listTools(),
        auraClient.listPendingApprovals(),
        auraClient.listAuditEvents(40),
        auraClient.getVoiceStatus(),
        auraClient.listVoiceDevices(),
        auraClient.getSttStatus(),
        auraClient.getTtsStatus(),
        auraClient.getWakeWordStatus(),
      ]);
      setTools(toolRes.tools);
      setPendingApprovals(pendingRes.approvals);
      setAuditEvents(auditRes.events);
      setVoiceStatus(vStat);
      setVoiceDevices(vDevs);
      setSttStatus(sStat);
      setTtsStatus(tStat);
      setWakeStatus(wStat);
    } catch {
      // Surface backend connectivity errors via loadInitial / action handlers.
    }
  }

  function releaseMicHandle() {
    if (micHandleRef.current) {
      micHandleRef.current.stop();
      micHandleRef.current = null;
    }
  }

  async function handleSttLanguageChange(lang: SttLanguage) {
    try {
      const res = await auraClient.setSttLanguage(lang);
      setSttStatus(res);
    } catch (err) {
      setVoiceFeedback(`Language error: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleVoiceAction(
    action: 'ptt_start' | 'ptt_stop' | 'mute' | 'stop' | 'sapi_test' | 'sapi_stop' | 'stt_clear',
  ) {
    setVoiceFeedback(null);
    try {
      if (action === 'ptt_start') {
        if (micHandleRef.current) {
          setVoiceFeedback('Microphone session is already active.');
          return;
        }
        const started = await auraClient.startSttPtt();
        setSttStatus(started);
        setSttPreview('Requesting microphone…');
        const handle = await startMicCapture({
          onChunk: (samples, sr) => {
            void auraClient
              .pushSttChunk(samples, sr)
              .then((c) => {
                setSttPreview(c.preview);
                setSttStatus((prev) =>
                  prev
                    ? {
                        ...prev,
                        state: c.state,
                        speech_detected: c.speech_detected,
                        buffered_seconds: c.buffered_seconds,
                      }
                    : prev,
                );
              })
              .catch((err) => {
                releaseMicHandle();
                setVoiceFeedback(`Capture stopped: ${err instanceof Error ? err.message : String(err)}`);
              });
          },
          onError: (msg) => {
            releaseMicHandle();
            void auraClient.cancelStt().then(setSttStatus).catch(() => {});
            setVoiceFeedback(`Mic error: ${msg}`);
          },
          onEnded: () => {
            releaseMicHandle();
            void auraClient.cancelStt().then(setSttStatus).catch(() => {});
            setVoiceFeedback('Microphone disconnected.');
          },
        });
        micHandleRef.current = handle;
        setSttPreview('Listening locally… speak now.');
        setVoiceStatus(await auraClient.getVoiceStatus());
      } else if (action === 'ptt_stop') {
        releaseMicHandle();
        setSttPreview('Transcribing locally…');
        setSttStatus((prev) => (prev ? { ...prev, state: 'transcribing' } : prev));
        const res = await auraClient.finishStt();
        setSttPreview('');
        setSttTranscript(res.text);
        if (res.text) {
          setDraft((prev) => (prev.trim() ? `${prev.trim()} ${res.text}` : res.text));
        }
        setSttStatus(await auraClient.getSttStatus());
        setVoiceStatus(await auraClient.getVoiceStatus());
        setVoiceFeedback(
          res.text
            ? `Transcribed (${res.language}, ${res.inference_ms.toFixed(0)} ms). Review & press Enter / Transmit.`
            : 'No speech detected in clip.',
        );
      } else if (action === 'mute') {
        releaseMicHandle();
        setSttPreview('');
        setSttStatus(await auraClient.cancelStt());
        setVoiceStatus(await auraClient.muteVoice());
        setVoiceFeedback('Microphone muted & buffers cleared.');
      } else if (action === 'stop') {
        releaseMicHandle();
        setSttPreview('');
        setSttStatus(await auraClient.cancelStt());
        setVoiceStatus(await auraClient.stopVoice());
        setVoiceFeedback('Voice session stopped and resources released.');
      } else if (action === 'stt_clear') {
        setSttTranscript('');
        setSttPreview('');
        setSttStatus(await auraClient.clearStt());
      } else if (action === 'sapi_test') {
        const res = await auraClient.speakSapiEnglish('Aura local English voice fallback ready.');
        setVoiceFeedback(`Speaking via ${res.voice_name} (English-only fallback).`);
      } else if (action === 'sapi_stop') {
        const res = await auraClient.stopSapi();
        setVoiceStatus(res);
        setVoiceFeedback('Playback stopped.');
      }
    } catch (err) {
      releaseMicHandle();
      setSttPreview('');
      setVoiceFeedback(`Voice error: ${err instanceof Error ? err.message : String(err)}`);
      void auraClient.cancelStt().then(setSttStatus).catch(() => {});
    }
  }

  async function handleSelectMic(deviceId: string) {
    setVoiceFeedback(null);
    try {
      const res = await auraClient.selectVoiceInput(deviceId);
      setVoiceStatus(res);
      setVoiceFeedback('Microphone device updated (metadata only; mic stays muted).');
    } catch (err) {
      setVoiceFeedback(`Device error: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleUpdateTtsPrefs(patch: Partial<{ engine: TtsEngineChoice; voice: string; speed: number; volume: number; auto_speak: boolean }>) {
    if (!ttsStatus) return;
    setVoiceFeedback(null);
    try {
      const next = { ...ttsStatus.preferences, ...patch };
      const res = await auraClient.updateTtsPreferences(next);
      setTtsStatus(res);
      setVoiceFeedback('Voice preferences saved locally (encrypted SQLCipher settings).');
    } catch (err) {
      setVoiceFeedback(`TTS settings error: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleToggleWakeWord(enable: boolean) {
    setVoiceFeedback(null);
    try {
      const res = enable
        ? await auraClient.configureWakeWord(true, 'HEY AURA', 0.25)
        : await auraClient.disableWakeWord();
      setWakeStatus(res);
      setVoiceFeedback(enable ? 'Wake word enabled (local only).' : 'Wake word disabled and released.');
    } catch (err) {
      setVoiceFeedback(`Wake word unavailable: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleInterruptVoice() {
    releaseMicHandle();
    setSttPreview('');
    try {
      await auraClient.interruptVoiceConversation();
      setTtsStatus(await auraClient.getTtsStatus());
      setSttStatus(await auraClient.getSttStatus());
      setVoiceFeedback('Interrupted playback and generation.');
    } catch (err) {
      setVoiceFeedback(`Interrupt error: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function loadInitial() {
    try {
      const [sys, list, cfg] = await Promise.all([
        auraClient.getStatus(),
        auraClient.listConversations(),
        auraClient.getSettings(),
      ]);
      setStatus(sys);
      setConversations(list.conversations);
      setSettings(cfg);
      setError(null);
      await refreshGovernance();
      logLocal(
        sys.encryption_decision === 'sqlcipher' && sys.persistence_mode === 'sqlite'
          ? 'Encrypted vault online'
          : 'Backend connected',
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      logLocal('Backend connection error');
    }
  }

  async function handleProposeTool(toolName: string, args: Record<string, unknown> = {}) {
    setToolBusy(true);
    setToolFeedback(null);
    setError(null);
    try {
      const res = await auraClient.proposeTool(toolName, args, activeId);
      if (res.status === 'executed') {
        setToolFeedback(`Executed ${res.tool_name} (Tier ${res.risk_tier}).`);
        logLocal(`Tool ok: ${res.tool_name}`);
      } else if (res.status === 'pending_approval' && res.approval_preview) {
        setToolFeedback(`Approval required for ${res.tool_name}. Review in Automation drawer.`);
        logLocal(`Approval queued: ${res.tool_name}`);
        setDrawer('automation');
      } else {
        setToolFeedback(`Blocked: ${res.reason ?? 'Rejected by Aura policy.'}`);
        logLocal(`Tool blocked: ${res.tool_name}`);
      }
      await refreshGovernance();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setToolFeedback(`Error: ${msg}`);
      logLocal('Tool proposal error');
    } finally {
      setToolBusy(false);
    }
  }

  async function handleDecideApproval(
    approvalId: string,
    decision: 'approve' | 'deny',
    actionHash: string,
  ) {
    setToolBusy(true);
    setToolFeedback(null);
    try {
      const res = await auraClient.decideApproval(approvalId, decision, actionHash);
      if (res.status === 'executed') {
        setToolFeedback(`Approved and executed ${res.tool_name}.`);
        logLocal(`Approved: ${res.tool_name}`);
      } else if (res.status === 'rejected') {
        setToolFeedback(`Rejected ${res.tool_name}. Nothing was executed.`);
        logLocal(`Rejected: ${res.tool_name}`);
      } else if (res.status === 'expired') {
        setToolFeedback(`Approval expired for ${res.tool_name}. Nothing was executed.`);
        logLocal(`Expired: ${res.tool_name}`);
      } else {
        setToolFeedback(`Execution failed: ${res.error ?? 'Unknown error'}`);
        logLocal(`Failed: ${res.tool_name}`);
      }
      await refreshGovernance();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setToolFeedback(`Decision rejected: ${msg}`);
      await refreshGovernance();
    } finally {
      setToolBusy(false);
    }
  }

  async function refreshConversations(query = searchQuery) {
    try {
      const res = query.trim()
        ? await auraClient.searchConversations(query)
        : await auraClient.listConversations();
      setConversations(res.conversations);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleNewChat() {
    setDrawer(null);
    setError(null);
    setVoicePreview(false);
    try {
      const created = await auraClient.createConversation('New conversation');
      setActiveId(created.id);
      setMessages([]);
      await refreshConversations('');
      setSearchQuery('');
      logLocal('New conversation opened');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleSelectConversation(id: string) {
    setDrawer(null);
    setError(null);
    try {
      const history = await auraClient.getMessages(id);
      setActiveId(history.conversation.id);
      setMessages(history.messages);
      logLocal('Loaded thread history');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleSearchChange(value: string) {
    setSearchQuery(value);
    await refreshConversations(value);
  }

  async function submitMessage(rawText: string) {
    const text = rawText.trim();
    if (!text || isSending) return;
    const reqId = `req-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    setDrawer(null);
    setVoicePreview(false);
    setError(null);
    setDraft('');
    setStreamingReply('');
    setIsSending(true);
    activeReqRef.current = reqId;
    setMessages((prev) => [...prev, buildUserMessage(activeId, text)]);
    logLocal('Command transmitted');

    const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
    try {
      if (inTauri) {
        await auraClient.sendChatStream(activeId, text, reqId);
        return;
      }
      const reply = await auraClient.sendChat(activeId, text);
      setMessages((prev) => [...prev, buildAssistantMessage(reply)]);
      await refreshConversations();
      logLocal(`Reply (${reply.provider})`);
      activeReqRef.current = null;
      setIsSending(false);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      setStreamingReply('');
      activeReqRef.current = null;
      setIsSending(false);
      logLocal('Request failed');
    }
  }

  async function handleCancelGeneration() {
    const reqId = activeReqRef.current;
    if (!reqId) return;
    try {
      await auraClient.cancelChat(reqId);
      setStreamingReply('');
      activeReqRef.current = null;
      setIsSending(false);
      logLocal('Stop requested');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitMessage(draft);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void submitMessage(draft);
    }
  }

  async function handleToggleHud() {
    try {
      const vis = await auraClient.toggleHudWindow();
      logLocal(vis ? 'HUD overlay shown' : 'HUD overlay hidden');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const backendOnline = status?.status === 'ok';
  const providerBadge = formatProviderBadge(status, isSending);
  const dbEncryptedActive =
    backendOnline &&
    status?.encryption_decision === 'sqlcipher' &&
    status?.persistence_mode === 'sqlite';

  const micActive =
    sttStatus?.state === 'listening' ||
    sttStatus?.state === 'speech_detected' ||
    voiceStatus?.state === 'listening' ||
    voiceStatus?.state === 'speech_detected';
  const coreState: AuraCoreState = isSending || sttStatus?.state === 'transcribing'
    ? 'thinking'
    : error || voiceStatus?.state === 'error' || sttStatus?.state === 'error'
      ? 'error'
      : !backendOnline
        ? 'offline'
        : micActive || voicePreview
          ? 'listening'
          : 'idle';

  const stateCaption = isSending
    ? 'THINKING'
    : error
      ? 'ERROR'
      : !backendOnline
        ? 'OFFLINE'
        : voicePreview
          ? 'LISTENING · PREVIEW'
          : 'STANDBY · READY';

  return (
    <div className="aura-hud-root" data-state={coreState}>
      <div
        className={`sys-pulse-beam ${
          isSending ? 'active' : error ? 'error' : !backendOnline ? 'offline' : ''
        }`}
        aria-hidden="true"
      />
      <div className="holo-grid" aria-hidden="true" />
      <div className="holo-vignette" aria-hidden="true" />

      {/* Top Holographic Command Header */}
      <header className="cmd-header">
        <div className="cmd-brand">
          <AuraLogo size={32} />
          <div className="cmd-wordmark">
            <span className="cmd-title">AURA</span>
            <span className="cmd-sub">PERSONAL AI COMMAND OS</span>
          </div>
        </div>

        <nav className="cmd-nav" aria-label="Aura systems">
          <button
            type="button"
            className={`cmd-nav-btn ${drawer === null ? 'active' : ''}`}
            onClick={() => setDrawer(null)}
          >
            Core
          </button>
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`cmd-nav-btn ${drawer === item.id ? 'active' : ''}`}
              onClick={() => setDrawer(drawer === item.id ? null : item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="cmd-right">
          <div className="cmd-clock" aria-label="Local clock">
            <span className="cmd-clock-time">{clock.time}</span>
            <span className="cmd-clock-date">{clock.date}</span>
          </div>
          <button type="button" className="cmd-action" onClick={() => void handleToggleHud()}>
            HUD
          </button>
          <button
            type="button"
            className="cmd-action"
            onClick={() => void loadInitial()}
            title="Reconnect to local backend"
          >
            Sync
          </button>
        </div>
      </header>

      {/* Compact Live Status Ribbon */}
      <div className="status-ribbon">
        <span className={`hud-pill ${error ? 'err' : backendOnline ? 'ok' : 'warn'}`}>
          <span className={`dot ${error ? 'err' : backendOnline ? 'ok' : 'warn'}`} />
          <span>{backendOnline ? 'Backend Online' : 'Backend Offline'}</span>
        </span>
        <span className={`hud-pill ${providerBadge.tone}`}>
          <span>{providerBadge.label}</span>
        </span>
        <span className={`hud-pill ${dbEncryptedActive ? 'ok' : 'warn'}`}>
          <span>{dbEncryptedActive ? 'SQLCipher AES-256' : 'DB Not Active'}</span>
        </span>
        <span className="hud-pill">
          <span>127.0.0.1 Only</span>
        </span>
        {pendingApprovals.length > 0 && (
          <button
            type="button"
            className="hud-pill warn hud-pill-btn-link"
            onClick={() => setDrawer('automation')}
          >
            <span>{pendingApprovals.length} Approval Pending</span>
          </button>
        )}
      </div>

      {/* Main Full-Bleed Holographic Stage */}
      <main className="holo-stage">
        {/* Left Floating Transcript Panel */}
        <aside className="float-panel float-left">
          <div className="glass-panel transcript-panel">
            <div className="panel-head">
              <span className="panel-label">Transcript</span>
              <div style={{ display: 'flex', gap: '6px' }}>
                <button type="button" className="mini-btn" onClick={() => setDrawer('history')}>
                  All ({conversations.length})
                </button>
                <button type="button" className="mini-btn" onClick={() => void handleNewChat()}>
                  + New
                </button>
              </div>
            </div>

            <div className="transcript-body" aria-live="polite">
              {messages.length === 0 ? (
                <div className="t-empty">
                  <strong>Hello, I&apos;m Aura.</strong>
                  <span>
                    Local holographic command interface running on an authenticated loopback
                    bridge. Active engine: <em>MockProvider</em> (no AI model or cloud API connected).
                  </span>
                </div>
              ) : (
                messages.map((msg) => (
                  <div key={msg.id} className={`msg ${msg.role}`}>
                    <div className="msg-text">{msg.content}</div>
                    <span className="msg-meta">
                      {msg.role === 'user' ? 'YOU' : `AURA · ${msg.provider.toUpperCase()}`}
                      {formatTimeLabel(msg.created_at) ? ` · ${formatTimeLabel(msg.created_at)}` : ''}
                    </span>
                  </div>
                ))
              )}
              {isSending && streamingReply && (
                <div className="msg assistant">
                  <div className="msg-text">{streamingReply}</div>
                  <span className="msg-meta">
                    AURA · STREAMING{status?.model_name ? ` · ${status.model_name.toUpperCase()}` : ''}
                  </span>
                </div>
              )}
              <div ref={endRef} />
            </div>

            {error && (
              <div className="error-box" role="alert" style={{ marginTop: '8px' }}>
                {error}
              </div>
            )}
          </div>
        </aside>

        {/* Dominant Central 3D Holographic AI Core */}
        <section className="core-centerpiece" aria-label="Aura AI Core">
          <button
            type="button"
            className="core-trigger"
            onClick={() => setVoicePreview((v) => !v)}
            title="Click to toggle listening preview (local STT scheduled Phase 5)"
            aria-label={`Aura Core (${coreState}). Click to toggle listening preview.`}
          >
            <AuraCore state={coreState} size={356} />
          </button>
          <AudioWaveform state={coreState} />
          <div className="core-state-caption">
            <span className={`dot ${error ? 'err' : backendOnline ? 'cyan' : 'warn'}`} />
            <span>{stateCaption}</span>
          </div>
          <div className="core-subtitle">
            {backendOnline
              ? 'Encrypted local session ready · Enter a directive below'
              : 'Waiting for authenticated loopback backend connection'}
          </div>
        </section>

        {/* Right Floating Telemetry & Directives Rail */}
        <aside className="float-panel float-right">
          <div className="glass-panel">
            <div className="panel-head">
              <span className="panel-label">Security Matrix</span>
              <button type="button" className="mini-btn" onClick={() => setDrawer('privacy')}>
                Inspect
              </button>
            </div>
            <div className="metric-rows">
              <div className="metric-row">
                <span className="metric-k">Loopback</span>
                <span className="metric-v ok">127.0.0.1</span>
              </div>
              <div className="metric-row">
                <span className="metric-k">Pipe Auth</span>
                <span className="metric-v ok">256-BIT STDIN</span>
              </div>
              <div className="metric-row">
                <span className="metric-k">Vault DB</span>
                <span className={`metric-v ${dbEncryptedActive ? 'ok' : 'warn'}`}>
                  {dbEncryptedActive ? 'AES-256 ON' : 'INACTIVE'}
                </span>
              </div>
              <div className="metric-row">
                <span className="metric-k">Telemetry</span>
                <span className="metric-v ok">DISABLED</span>
              </div>
              <div className="metric-row">
                <span className="metric-k">Shell Exec</span>
                <span className="metric-v ok">BLOCKED</span>
              </div>
            </div>
          </div>

          <div className="glass-panel">
            <div className="panel-head">
              <span className="panel-label">Quick Directives</span>
            </div>
            <div className="directive-list">
              {QUICK_DIRECTIVES.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="directive-btn"
                  onClick={() => void submitMessage(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>

          <div className="glass-panel">
            <div className="panel-head">
              <span className="panel-label">Session Activity</span>
            </div>
            <div className="activity-list">
              {activity.length === 0 ? (
                <span style={{ color: 'var(--text-muted)' }}>No events yet.</span>
              ) : (
                activity.map((item) => (
                  <div key={item.id} className="activity-item">
                    <span>{item.label}</span>
                    <span className="activity-time">{item.time}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </main>

      {/* Bottom Floating Command Capsule + Global Push-to-Talk Bar */}
      <footer className="cmd-dock-wrap">
        {(micActive || sttStatus?.state === 'transcribing' || sttPreview) && (
          <div className="ptt-inline-bar" role="status" aria-live="polite">
            <span className={`dot ${micActive ? 'ok' : sttStatus?.state === 'transcribing' ? 'cyan' : 'warn'}`} />
            <span className="ptt-inline-state">
              {(sttStatus?.state ?? 'muted').toUpperCase()}
            </span>
            <span className="ptt-inline-text">
              {sttPreview || (micActive ? 'Listening locally…' : 'Processing locally…')}
            </span>
            {micActive && (
              <button
                type="button"
                className="mini-btn"
                onClick={() => void handleVoiceAction('ptt_stop')}
              >
                Stop &amp; Transcribe
              </button>
            )}
            <button
              type="button"
              className="mini-btn"
              onClick={() => void handleVoiceAction('mute')}
            >
              Cancel
            </button>
          </div>
        )}
        <form className="cmd-capsule" onSubmit={handleFormSubmit}>
          <button
            type="button"
            className={`capsule-icon-btn ${micActive ? 'active' : ''}`}
            disabled={!backendOnline || sttStatus?.state === 'transcribing'}
            title={micActive ? 'Stop recording & transcribe locally' : 'Push-to-Talk (local Whisper STT, muted by default)'}
            aria-label={micActive ? 'Stop Push-to-Talk recording' : 'Start Push-to-Talk voice input'}
            onClick={() => void handleVoiceAction(micActive ? 'ptt_stop' : 'ptt_start')}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 4a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V7a3 3 0 0 1 3-3Z" />
              <path d="M6 12a6 6 0 0 0 12 0M12 18v3" />
            </svg>
          </button>
          <textarea
            rows={1}
            placeholder="Ask Aura or enter a local directive…"
            aria-label="Message Aura"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
          />
          {isSending ? (
            <button
              type="button"
              className="approval-btn reject"
              style={{ flex: '0 0 auto', padding: '0 14px', height: '36px' }}
              onClick={() => void handleCancelGeneration()}
            >
              Stop
            </button>
          ) : (
            <button
              type="submit"
              className="cmd-transmit"
              disabled={!draft.trim()}
            >
              Transmit
            </button>
          )}
        </form>
        <div className="cmd-hint-line">
          <span>ENTER transmit · SHIFT + ENTER newline · click core to preview listening</span>
          <span>
            {status?.provider ?? 'mock'} · {dbEncryptedActive ? 'SQLCipher AES-256' : 'awaiting DB'}
          </span>
        </div>
      </footer>

      {/* Slide-Over Glass Drawers for All Navigation Systems */}
      {drawer !== null && (
        <div className="drawer-scrim" onClick={() => setDrawer(null)}>
          <aside className="drawer-sheet" role="dialog" aria-label={drawer} onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <h2>
                {drawer === 'history' && 'Conversation History'}
                {drawer === 'memory' && 'AI Memory'}
                {drawer === 'voice' && 'Voice Assistant'}
                {drawer === 'tools' && 'Tool Registry'}
                {drawer === 'automation' && 'Automation Approvals'}
                {drawer === 'privacy' && 'Privacy & Security'}
                {drawer === 'settings' && 'System Settings'}
              </h2>
              <button type="button" className="mini-btn" onClick={() => setDrawer(null)}>
                Close
              </button>
            </div>

            {drawer === 'history' && (
              <>
                <p className="drawer-note">
                  {dbEncryptedActive
                    ? 'Stored and indexed locally via FTS5 inside SQLCipher AES-256.'
                    : 'Waiting for encrypted SQLCipher backend verification.'}
                </p>
                <input
                  type="search"
                  className="drawer-search"
                  placeholder="Search conversations…"
                  aria-label="Search conversations"
                  value={searchQuery}
                  onChange={(e) => void handleSearchChange(e.target.value)}
                />
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {conversations.length === 0 ? (
                    <p className="drawer-note">No conversations recorded yet.</p>
                  ) : (
                    conversations.map((conv) => (
                      <button
                        key={conv.id}
                        type="button"
                        className="history-item"
                        onClick={() => void handleSelectConversation(conv.id)}
                      >
                        <span>{conv.title}</span>
                        <span className="hud-pill">{conv.message_count} MSG</span>
                      </button>
                    ))
                  )}
                </div>
              </>
            )}

            {drawer === 'memory' && (
              <div className="glass-panel">
                <p className="drawer-note">
                  Encrypted <code>memories</code> and <code>memories_fts</code> tables exist in
                  SQLCipher schema v1. Interactive memory inspection, editing, and export UI will
                  be implemented in an upcoming phase.
                </p>
                <div className="metric-rows" style={{ marginTop: '12px' }}>
                  <div className="metric-row"><span className="metric-k">Engine</span><span className="metric-v">{dbEncryptedActive ? 'SQLCipher 4 AES-256' : 'Offline'}</span></div>
                  <div className="metric-row"><span className="metric-k">Search</span><span className="metric-v">FTS5 (local)</span></div>
                  <div className="metric-row"><span className="metric-k">Cloud Sync</span><span className="metric-v ok">DISABLED</span></div>
                </div>
              </div>
            )}

            {drawer === 'voice' && (
              <>
                <div className="glass-panel">
                  <p className="drawer-note">
                    <strong>Offline Push-to-Talk STT</strong> (Silero VAD + Whisper Base INT8).
                    Audio stays in local memory and is cleared immediately after transcription.
                    Recognized text is <strong>never</strong> auto-executed; review before sending
                    to Aura Chat. Wake word &amp; Hindi TTS remain <strong>OFF</strong>.
                  </p>
                  <div className="metric-rows" style={{ marginTop: '10px' }}>
                    <div className="metric-row">
                      <span className="metric-k">STT State</span>
                      <span className={`metric-v ${micActive ? 'ok' : sttStatus?.state === 'error' ? 'err' : 'cyan'}`}>
                        {(sttStatus?.state ?? 'muted').toUpperCase()}
                      </span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">Microphone</span>
                      <span className={`metric-v ${micActive ? 'warn' : 'ok'}`}>
                        {micActive ? 'ACTIVE (PTT)' : 'MUTED'}
                      </span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">OS Mic Consent</span>
                      <span className="metric-v">{(voiceStatus?.mic_consent ?? 'unknown').toUpperCase()}</span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">STT Model</span>
                      <span className={`metric-v ${sttStatus?.model_present ? 'ok' : 'warn'}`}>
                        {sttStatus?.model_present
                          ? sttStatus.model_loaded
                            ? 'LOADED (INT8 CPU)'
                            : 'WHISPER-BASE READY'
                          : 'MISSING'}
                      </span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">Silero VAD</span>
                      <span className={`metric-v ${voiceStatus?.vad_model_present ? 'ok' : 'warn'}`}>
                        {voiceStatus?.vad_model_present ? 'READY (CPU)' : 'MISSING'}
                      </span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">TTS Engine</span>
                      <span className="metric-v">
                        {voiceStatus?.tts_engine === 'windows_sapi_en_only'
                          ? `SAPI EN (${voiceStatus.sapi_voices.length}) · Stage 4 pending`
                          : 'UNAVAILABLE'}
                      </span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">Wake Word / Recording</span>
                      <span className="metric-v ok">OFF (Stage 6 opt-in)</span>
                    </div>
                  </div>
                </div>

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Push-to-Talk &amp; Device</span>
                    <button type="button" className="mini-btn" onClick={() => void refreshGovernance()}>
                      Refresh
                    </button>
                  </div>
                  <div className="sandbox-form">
                    <select
                      className="drawer-search"
                      aria-label="Select microphone input device"
                      value={voiceStatus?.selected_input_device ?? ''}
                      onChange={(e) => {
                        if (e.target.value) void handleSelectMic(e.target.value);
                      }}
                    >
                      <option value="">Default microphone…</option>
                      {(voiceDevices?.inputs ?? []).map((dev) => (
                        <option key={dev.id} value={dev.id}>
                          {dev.name}
                        </option>
                      ))}
                    </select>
                    <select
                      className="drawer-search"
                      aria-label="Recognition language"
                      value={sttStatus?.language ?? 'auto'}
                      onChange={(e) => void handleSttLanguageChange(e.target.value as SttLanguage)}
                    >
                      <option value="auto">Language: Auto-detect</option>
                      <option value="en">Language: English (en)</option>
                      <option value="hi">Language: Hindi (hi)</option>
                    </select>
                  </div>

                  <div className="approval-actions" style={{ marginTop: '10px', flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="approval-btn approve"
                      disabled={!backendOnline || sttStatus?.state === 'transcribing'}
                      onClick={() =>
                        void handleVoiceAction(micActive ? 'ptt_stop' : 'ptt_start')
                      }
                    >
                      {micActive ? 'Stop Recording' : 'Start Push-to-Talk'}
                    </button>
                    <button
                      type="button"
                      className="approval-btn reject"
                      disabled={!backendOnline}
                      onClick={() => void handleVoiceAction('mute')}
                    >
                      Mute
                    </button>
                  </div>

                  {sttPreview && (
                    <div className="tool-feedback" role="status" style={{ marginTop: '8px' }}>
                      {sttPreview}
                    </div>
                  )}

                  <div className="sandbox-form" style={{ marginTop: '10px' }}>
                    <span className="metric-k">Final Transcription (editable before sending)</span>
                    <textarea
                      rows={3}
                      className="drawer-search"
                      aria-label="Recognized speech transcript"
                      value={sttTranscript}
                      onChange={(e) => setSttTranscript(e.target.value)}
                      placeholder="Transcribed speech appears here…"
                    />
                    <div className="approval-actions">
                      <button
                        type="button"
                        className="approval-btn approve"
                        disabled={!sttTranscript.trim() || isSending}
                        onClick={() => {
                          const text = sttTranscript.trim();
                          setSttTranscript('');
                          void submitMessage(text);
                        }}
                      >
                        Send to Aura Chat
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => void handleVoiceAction('stt_clear')}
                      >
                        Clear
                      </button>
                    </div>
                  </div>

                  <div className="approval-actions" style={{ marginTop: '8px' }}>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!backendOnline || voiceStatus?.tts_engine !== 'windows_sapi_en_only'}
                      onClick={() => void handleVoiceAction('sapi_test')}
                    >
                      Test SAPI (EN)
                    </button>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!backendOnline}
                      onClick={() => void handleVoiceAction('sapi_stop')}
                    >
                      Stop Speech
                    </button>
                  </div>

                  {voiceFeedback && (
                    <div className="tool-feedback" role="status" style={{ marginTop: '8px' }}>
                      {voiceFeedback}
                    </div>
                  )}
                </div>

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Offline TTS &amp; Auto-Speak</span>
                    <span className={`hud-pill ${ttsStatus?.active_engine !== 'unavailable' ? 'ok' : 'warn'}`}>
                      {ttsStatus?.active_engine === 'kokoro'
                        ? 'Kokoro EN+HI'
                        : ttsStatus?.active_engine === 'windows_sapi_en_only'
                          ? 'SAPI EN Only'
                          : 'Unavailable'}
                    </span>
                  </div>
                  <div className="sandbox-form">
                    <select
                      className="drawer-search"
                      aria-label="TTS engine selection"
                      value={ttsStatus?.preferences.engine ?? 'auto'}
                      onChange={(e) => void handleUpdateTtsPrefs({ engine: e.target.value as TtsEngineChoice })}
                    >
                      <option value="auto">Engine: Auto (Kokoro → SAPI EN)</option>
                      <option value="sapi">Engine: Windows SAPI (EN only)</option>
                      <option value="kokoro">Engine: Kokoro-82M (if installed)</option>
                    </select>
                    <select
                      className="drawer-search"
                      aria-label="TTS voice selection"
                      value={ttsStatus?.preferences.voice ?? ''}
                      onChange={(e) => void handleUpdateTtsPrefs({ voice: e.target.value })}
                    >
                      {(ttsStatus?.available_voices ?? []).map((v) => (
                        <option key={v} value={v}>
                          {v}
                        </option>
                      ))}
                    </select>
                    <div className="metric-row">
                      <span className="metric-k">Speed ({(ttsStatus?.preferences.speed ?? 1).toFixed(1)}×)</span>
                      <input
                        type="range"
                        aria-label="TTS speed"
                        min={0.5}
                        max={2}
                        step={0.1}
                        value={ttsStatus?.preferences.speed ?? 1}
                        onChange={(e) => void handleUpdateTtsPrefs({ speed: Number(e.target.value) })}
                      />
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">Volume ({Math.round((ttsStatus?.preferences.volume ?? 0.9) * 100)}%)</span>
                      <input
                        type="range"
                        aria-label="TTS volume"
                        min={0}
                        max={1}
                        step={0.1}
                        value={ttsStatus?.preferences.volume ?? 0.9}
                        onChange={(e) => void handleUpdateTtsPrefs({ volume: Number(e.target.value) })}
                      />
                    </div>
                    <label className="metric-row" style={{ cursor: 'pointer' }}>
                      <span className="metric-k">Auto-speak replies (OFF by default)</span>
                      <input
                        type="checkbox"
                        checked={Boolean(ttsStatus?.preferences.auto_speak)}
                        onChange={(e) => void handleUpdateTtsPrefs({ auto_speak: e.target.checked })}
                      />
                    </label>
                    <div className="approval-actions">
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={!backendOnline || ttsStatus?.active_engine === 'unavailable'}
                        onClick={() =>
                          void auraClient
                            .speakTts('Aura local offline voice response is ready.')
                            .then(setTtsStatus)
                            .catch((err) => setVoiceFeedback(String(err)))
                        }
                      >
                        Play Test
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={!backendOnline}
                        onClick={() => void handleInterruptVoice()}
                      >
                        Interrupt / Stop
                      </button>
                    </div>
                  </div>
                  {!ttsStatus?.kokoro_model_present && (
                    <p className="msg-meta" style={{ marginTop: '6px' }}>
                      Hindi TTS requires optional Kokoro-82M download (pending GPL-3.0 espeak-ng review).
                    </p>
                  )}
                </div>

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Optional Wake Word (&quot;Hey Aura&quot;)</span>
                    <span className={`hud-pill ${wakeStatus?.enabled ? 'warn' : 'ok'}`}>
                      {wakeStatus?.enabled ? 'ON' : 'OFF (Default)'}
                    </span>
                  </div>
                  <p className="drawer-note">
                    Strictly opt-in. Requires installed KWS model &amp; RAM headroom. Push-to-Talk always remains available.
                  </p>
                  <div className="approval-actions" style={{ marginTop: '8px' }}>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!backendOnline || !wakeStatus?.model_present || Boolean(wakeStatus?.enabled)}
                      onClick={() => void handleToggleWakeWord(true)}
                    >
                      Enable Wake Word
                    </button>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!backendOnline || !wakeStatus?.enabled}
                      onClick={() => void handleToggleWakeWord(false)}
                    >
                      Disable
                    </button>
                  </div>
                  {!wakeStatus?.model_present && (
                    <p className="msg-meta" style={{ marginTop: '6px' }}>
                      KWS model not installed yet (awaiting approval).
                    </p>
                  )}
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '10px', padding: '6px 0' }}>
                  <AuraCore state={previewState} size={185} />
                  <AudioWaveform state={previewState} />
                </div>
              </>
            )}

            {drawer === 'tools' && (
              <>
                <div className="glass-panel">
                  <p className="drawer-note">
                    Strict static allowlist enforced on the backend. Shell execution, PowerShell,
                    <code> eval</code>, <code>exec</code>, and unrestricted filesystem access are
                    permanently disabled.
                  </p>
                  <div className="metric-rows" style={{ marginTop: '10px' }}>
                    <div className="metric-row">
                      <span className="metric-k">Registered Tools</span>
                      <span className="metric-v">{tools.length}</span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-k">Shell Execution</span>
                      <span className="metric-v ok">PERMANENTLY BLOCKED</span>
                    </div>
                  </div>
                </div>

                {toolFeedback && (
                  <div className="tool-feedback" role="status">
                    {toolFeedback}
                  </div>
                )}

                <div className="tool-list">
                  {tools.map((tool) => (
                    <div key={tool.tool_id} className="tool-card">
                      <div className="approval-head">
                        <span className="approval-tool">{tool.tool_id}</span>
                        <span
                          className={`hud-pill ${
                            tool.blocked_by_policy || tool.risk_tier >= 3
                              ? 'err'
                              : tool.risk_tier === 2
                                ? 'warn'
                                : tool.risk_tier === 1
                                  ? 'cyan'
                                  : 'ok'
                          }`}
                        >
                          Tier {tool.risk_tier}
                          {tool.blocked_by_policy ? ' · Blocked' : ''}
                        </span>
                      </div>
                      <p className="drawer-note">{tool.description}</p>
                      <span className="msg-meta">Reversibility: {tool.reversibility}</span>
                      <div style={{ display: 'flex', gap: '6px', marginTop: '6px' }}>
                        {tool.tool_id === 'aura.get_status' && (
                          <button
                            type="button"
                            className="mini-btn"
                            disabled={toolBusy || !backendOnline}
                            onClick={() => void handleProposeTool('aura.get_status', {})}
                          >
                            Run Tier 0
                          </button>
                        )}
                        {tool.tool_id === 'aura.get_local_time' && (
                          <button
                            type="button"
                            className="mini-btn"
                            disabled={toolBusy || !backendOnline}
                            onClick={() => void handleProposeTool('aura.get_local_time', {})}
                          >
                            Run Tier 0
                          </button>
                        )}
                        {tool.tool_id === 'aura.get_app_info' && (
                          <button
                            type="button"
                            className="mini-btn"
                            disabled={toolBusy || !backendOnline}
                            onClick={() => void handleProposeTool('aura.get_app_info', {})}
                          >
                            Run Tier 0
                          </button>
                        )}
                        {tool.tool_id === 'aura.read_sandbox_file' && (
                          <button
                            type="button"
                            className="mini-btn"
                            disabled={toolBusy || !backendOnline}
                            onClick={() =>
                              void handleProposeTool('aura.read_sandbox_file', {
                                relative_path: sandboxFileName,
                              })
                            }
                          >
                            Read Sandbox File
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Propose Tier 2 Sandbox File</span>
                  </div>
                  <div className="sandbox-form">
                    <input
                      type="text"
                      className="drawer-search"
                      aria-label="Sandbox filename"
                      value={sandboxFileName}
                      onChange={(e) => setSandboxFileName(e.target.value)}
                      placeholder="note.txt"
                    />
                    <textarea
                      rows={2}
                      className="drawer-search"
                      aria-label="Sandbox file content"
                      value={sandboxContent}
                      onChange={(e) => setSandboxContent(e.target.value)}
                    />
                    <button
                      type="button"
                      className="approval-btn approve"
                      disabled={toolBusy || !backendOnline || !sandboxFileName.trim()}
                      onClick={() =>
                        void handleProposeTool('aura.create_sandbox_file', {
                          relative_path: sandboxFileName.trim(),
                          content: sandboxContent,
                        })
                      }
                    >
                      Propose Create File (Requires Approval)
                    </button>
                  </div>
                </div>
              </>
            )}

            {drawer === 'automation' && (
              <>
                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Pending Approvals ({pendingApprovals.length})</span>
                    <button
                      type="button"
                      className="mini-btn"
                      onClick={() => void refreshGovernance()}
                    >
                      Refresh
                    </button>
                  </div>
                  <p className="drawer-note">
                    Single-use SHA-256 tickets bound to exact parameters and this Main Window
                    session. Closing this drawer does <strong>not</strong> approve or execute any
                    action. HUD cannot approve Tier 2/3 actions.
                  </p>
                </div>

                {toolFeedback && (
                  <div className="tool-feedback" role="status">
                    {toolFeedback}
                  </div>
                )}

                {pendingApprovals.length === 0 ? (
                  <div className="glass-panel">
                    <p className="drawer-note">No pending approvals.</p>
                  </div>
                ) : (
                  pendingApprovals.map((item) => (
                    <ApprovalPreviewCard
                      key={item.approval_id}
                      preview={item}
                      nowMs={nowMs}
                      busy={toolBusy}
                      onDecide={(id, dec, hash) => void handleDecideApproval(id, dec, hash)}
                    />
                  ))
                )}

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Risk Classification Matrix</span>
                  </div>
                  <table className="tier-table">
                    <thead>
                      <tr><th>Tier</th><th>Risk</th><th>Approval Surface</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>0</td><td>Safe / Read-only</td><td>No approval required</td></tr>
                      <tr><td>1</td><td>Low / Allowlisted Read</td><td>Policy allowlist</td></tr>
                      <tr><td>2</td><td>Sensitive / Sandbox Write</td><td>Main Window ticket</td></tr>
                      <tr><td>3</td><td>High / Destructive</td><td>Blocked by policy</td></tr>
                    </tbody>
                  </table>
                </div>

                <div className="glass-panel">
                  <div className="panel-head">
                    <span className="panel-label">Append-Only Audit Log ({auditEvents.length})</span>
                  </div>
                  <div className="audit-list">
                    {auditEvents.length === 0 ? (
                      <p className="drawer-note">No audit events recorded yet.</p>
                    ) : (
                      auditEvents.slice(0, 20).map((evt) => (
                        <div key={evt.id} className="audit-item">
                          <div className="audit-top">
                            <span className="approval-tool">{evt.event_type}</span>
                            <span className="activity-time">
                              {formatTimeLabel(evt.ts) || evt.ts.slice(11, 19)}
                            </span>
                          </div>
                          <span className="msg-meta">
                            {evt.tool_name ?? 'system'}
                            {evt.risk_tier !== null ? ` · T${evt.risk_tier}` : ''}
                            {evt.result_status ? ` · ${evt.result_status}` : ''}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </>
            )}

            {drawer === 'privacy' && (
              <div className="glass-panel">
                <div className="metric-rows">
                  <div className="metric-row"><span className="metric-k">Network Bind</span><span className="metric-v ok">127.0.0.1 ONLY</span></div>
                  <div className="metric-row"><span className="metric-k">Auth Bridge</span><span className="metric-v ok">256-BIT STDIN PIPE</span></div>
                  <div className="metric-row"><span className="metric-k">Database</span><span className={`metric-v ${dbEncryptedActive ? 'ok' : 'warn'}`}>{dbEncryptedActive ? 'SQLCIPHER AES-256' : 'NOT VERIFIED'}</span></div>
                  <div className="metric-row"><span className="metric-k">Key Vault</span><span className="metric-v ok">CREDENTIAL MANAGER</span></div>
                  <div className="metric-row"><span className="metric-k">Telemetry</span><span className="metric-v ok">DISABLED</span></div>
                  <div className="metric-row"><span className="metric-k">Cloud AI</span><span className="metric-v ok">DISABLED</span></div>
                  <div className="metric-row"><span className="metric-k">Shell Exec</span><span className="metric-v ok">DISABLED</span></div>
                </div>
              </div>
            )}

            {drawer === 'settings' && (
              <div className="glass-panel">
                <p className="drawer-note" style={{ marginBottom: '10px' }}>
                  Read-only runtime configuration (sensitive credentials are never exposed to the UI).
                </p>
                <div className="metric-rows">
                  <div className="metric-row"><span className="metric-k">Provider</span><span className="metric-v">{settings?.provider ?? 'mock'}</span></div>
                  <div className="metric-row"><span className="metric-k">Persistence</span><span className="metric-v">{settings?.persistence_mode ?? 'offline'}</span></div>
                  <div className="metric-row"><span className="metric-k">Data Dir</span><span className="metric-v">{settings?.data_dir_planned ?? 'A:\\AuraData'}</span></div>
                  <div className="metric-row"><span className="metric-k">Vault Target</span><span className="metric-v">Aura/DatabaseKey/v1</span></div>
                  <div className="metric-row"><span className="metric-k">Tauri Caps</span><span className="metric-v">core:default</span></div>
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
