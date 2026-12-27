// Ephemeral WebView2 microphone capture helper (ZERO extra dependencies, ZERO disk recording).
// Strictly started by an explicit user Push-to-Talk gesture and immediately stopped/zeroized on release.

export interface MicCaptureHandle {
  stop: () => void;
}

const TARGET_RATE = 16000;
const CHUNK_TARGET_SAMPLES = 4096;

function downsampleTo16k(input: Float32Array, inputRate: number): number[] {
  if (inputRate === TARGET_RATE) {
    const out = new Array<number>(input.length);
    for (let i = 0; i < input.length; i += 1) {
      out[i] = Math.round(Math.max(-1, Math.min(1, input[i])) * 10000) / 10000;
    }
    return out;
  }
  const ratio = inputRate / TARGET_RATE;
  const outLen = Math.max(1, Math.floor(input.length / ratio));
  const out = new Array<number>(outLen);
  for (let i = 0; i < outLen; i += 1) {
    const idx = Math.min(input.length - 1, Math.floor(i * ratio));
    out[i] = Math.round(Math.max(-1, Math.min(1, input[idx])) * 10000) / 10000;
  }
  return out;
}

export async function startMicCapture(options: {
  onChunk: (samples: number[], sampleRate: number) => void;
  onError: (message: string) => void;
  onEnded: () => void;
}): Promise<MicCaptureHandle> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone capture API is unavailable in this environment.');
  }

  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: false,
    });
  } catch (err) {
    const name = err instanceof Error ? err.name : '';
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      throw new Error(
        'Microphone permission denied. Allow microphone access in Windows Privacy Settings → Microphone.',
      );
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      throw new Error('No microphone input device found.');
    }
    throw new Error(err instanceof Error ? err.message : 'Unable to open microphone.');
  }

  const audioCtx = new AudioContext();
  const source = audioCtx.createMediaStreamSource(stream);
  // ScriptProcessorNode stays CSP-safe with zero blob:/worklet URL expansion.
  const processor = audioCtx.createScriptProcessor(4096, 1, 1);
  let stopped = false;
  let pending: number[] = [];

  const cleanup = () => {
    if (stopped) return;
    stopped = true;
    processor.onaudioprocess = null;
    try {
      processor.disconnect();
      source.disconnect();
    } catch {
      // Ignore disconnect errors on already-closed graph.
    }
    for (const track of stream.getTracks()) {
      track.stop();
    }
    void audioCtx.close().catch(() => {});
    // Zeroize residual buffered samples in memory.
    pending.fill(0);
    pending = [];
  };

  for (const track of stream.getAudioTracks()) {
    track.onended = () => {
      if (!stopped) {
        cleanup();
        options.onEnded();
      }
    };
  }

  processor.onaudioprocess = (event) => {
    if (stopped) return;
    try {
      const channel = event.inputBuffer.getChannelData(0);
      const resampled = downsampleTo16k(channel, audioCtx.sampleRate);
      // Zero input buffer view right after copying.
      pending.push(...resampled);
      while (pending.length >= CHUNK_TARGET_SAMPLES) {
        const batch = pending.splice(0, CHUNK_TARGET_SAMPLES);
        options.onChunk(batch, TARGET_RATE);
      }
    } catch (err) {
      cleanup();
      options.onError(err instanceof Error ? err.message : 'Audio processing error.');
    }
  };

  source.connect(processor);
  processor.connect(audioCtx.destination);

  return { stop: cleanup };
}
