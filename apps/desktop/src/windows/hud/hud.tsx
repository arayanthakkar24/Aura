import { type FormEvent, StrictMode, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AudioWaveform } from '../../components/AudioWaveform';
import { AuraCore, type AuraCoreState } from '../../components/AuraCore';
import { truncatePreview } from '../../lib/chatState';
import { auraClient } from '../../lib/ipc';
import { type MicCaptureHandle, startMicCapture } from '../../lib/micCapture';
import type { SttUiState, VoiceState } from '../../types';
import './hud.css';

export function mapVoiceStateToCore(voiceState: VoiceState | SttUiState | 'thinking' | 'speaking' | 'idle'): AuraCoreState {
  if (voiceState === 'listening' || voiceState === 'speech_detected') return 'listening';
  if (voiceState === 'processing' || voiceState === 'transcribing') return 'processing';
  if (voiceState === 'thinking') return 'thinking';
  if (voiceState === 'speaking') return 'speaking';
  if (voiceState === 'error') return 'error';
  return 'idle';
}

export function HudOrb() {
  const [orbState, setOrbState] = useState<AuraCoreState>('idle');
  const [voiceState, setVoiceState] = useState<VoiceState | SttUiState>('muted');
  const [expanded, setExpanded] = useState<boolean>(false);
  const [input, setInput] = useState('');
  const [preview, setPreview] = useState('');
  const micRef = useRef<MicCaptureHandle | null>(null);

  const micActive = voiceState === 'listening' || voiceState === 'speech_detected';

  function releaseMic() {
    if (micRef.current) {
      micRef.current.stop();
      micRef.current = null;
    }
  }

  async function handleTogglePtt() {
    try {
      if (micActive) {
        releaseMic();
        setVoiceState('transcribing');
        setOrbState('processing');
        setPreview('Transcribing locally…');
        const res = await auraClient.finishStt();
        setVoiceState(res.state);
        setOrbState(mapVoiceStateToCore(res.state));
        if (res.text) {
          setInput(res.text);
          setPreview(truncatePreview(`Heard: ${res.text}`, 120));
        } else {
          setPreview('No speech detected.');
        }
        return;
      }
      if (micRef.current) return;
      const started = await auraClient.startSttPtt();
      setVoiceState(started.state);
      setOrbState(mapVoiceStateToCore(started.state));
      setPreview('Listening locally…');
      const handle = await startMicCapture({
        onChunk: (samples, sr) => {
          void auraClient
            .pushSttChunk(samples, sr)
            .then((c) => {
              setVoiceState(c.state);
              setOrbState(mapVoiceStateToCore(c.state));
              setPreview(c.preview);
            })
            .catch((err) => {
              releaseMic();
              setVoiceState('error');
              setOrbState('error');
              setPreview(truncatePreview(err instanceof Error ? err.message : String(err), 120));
            });
        },
        onError: (msg) => {
          releaseMic();
          void auraClient.cancelStt().catch(() => {});
          setVoiceState('error');
          setOrbState('error');
          setPreview(truncatePreview(msg, 120));
        },
        onEnded: () => {
          releaseMic();
          void auraClient.cancelStt().catch(() => {});
          setVoiceState('muted');
          setOrbState('idle');
          setPreview('Microphone disconnected.');
        },
      });
      micRef.current = handle;
    } catch (err) {
      releaseMic();
      setVoiceState('error');
      setOrbState('error');
      setPreview(truncatePreview(err instanceof Error ? err.message : String(err), 120));
    }
  }

  async function handleMuteToggle() {
    releaseMic();
    try {
      await auraClient.cancelStt();
      const res = await auraClient.muteVoice();
      setVoiceState(res.state);
      setOrbState(mapVoiceStateToCore(res.state));
      setPreview('Microphone muted.');
    } catch {
      setVoiceState('error');
      setOrbState('error');
    }
  }

  async function handleStop() {
    releaseMic();
    try {
      await auraClient.cancelStt();
      await auraClient.stopTts();
      const res = await auraClient.stopVoice();
      setVoiceState(res.state);
      setOrbState(mapVoiceStateToCore(res.state));
      setPreview('Voice stopped.');
    } catch {
      setVoiceState('error');
      setOrbState('error');
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || orbState === 'thinking') return;
    setInput('');
    setOrbState('thinking');
    setPreview('Thinking locally…');
    try {
      const reply = await auraClient.sendHudChat('hud-quick', text);
      setPreview(truncatePreview(reply.reply, 120));
      setOrbState('speaking');
    } catch (err) {
      setPreview(truncatePreview(err instanceof Error ? err.message : String(err), 120));
      setOrbState('error');
    }
  }

  async function handleFocusMain() {
    try {
      await auraClient.focusMainWindow();
    } catch {
      setOrbState('error');
    }
  }

  return (
    <div className="hud-shell">
      {expanded && (
        <div className="hud-drawer" role="region" aria-label="Aura HUD quick panel">
          <div className="hud-head">
            <span className="hud-state-label">
              {orbState} · {voiceState}
            </span>
            <div style={{ display: 'flex', gap: '4px' }}>
              <button
                type="button"
                className="hud-main-btn"
                disabled={voiceState === 'transcribing'}
                onClick={() => void handleTogglePtt()}
              >
                {micActive ? 'STOP' : 'MIC'}
              </button>
              <button type="button" className="hud-main-btn" onClick={() => void handleMuteToggle()}>
                MUTE
              </button>
              <button type="button" className="hud-main-btn" onClick={() => void handleStop()}>
                END
              </button>
              <button type="button" className="hud-main-btn" onClick={() => void handleFocusMain()}>
                MAIN
              </button>
            </div>
          </div>
          <AudioWaveform state={orbState} compact />
          {preview && (
            <div className={`hud-reply ${orbState === 'error' ? 'error' : ''}`} role="status">
              {preview}
            </div>
          )}
          <form className="hud-form" onSubmit={handleSubmit}>
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Aura…"
              aria-label="Quick message to Aura"
            />
            <button type="submit" className="hud-send" disabled={orbState === 'thinking' || !input.trim()}>
              SEND
            </button>
          </form>
        </div>
      )}

      <div className="hud-dock">
        <button
          type="button"
          className="hud-pill-btn"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
        >
          {expanded ? 'CLOSE' : orbState}
        </button>
        <button
          type="button"
          className="hud-orb-btn"
          onClick={() => setExpanded((v) => !v)}
          onDoubleClick={() => void handleFocusMain()}
          aria-label={`Aura HUD core (${orbState}). Click to expand or double-click to focus main window.`}
          title="Click to expand quick panel · Double-click to open main window"
        >
          <AuraCore state={orbState} size={102} />
        </button>
      </div>
    </div>
  );
}

if (typeof document !== 'undefined') {
  const rootEl = document.getElementById('hud-root');
  if (rootEl) {
    createRoot(rootEl).render(
      <StrictMode>
        <HudOrb />
      </StrictMode>,
    );
  }
}
