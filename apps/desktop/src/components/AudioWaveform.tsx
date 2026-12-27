import type { AuraCoreState } from './AuraCore';
import './AudioWaveform.css';

const BAR_WEIGHTS = [
  0.22, 0.34, 0.48, 0.32, 0.62, 0.78, 0.45, 0.88, 0.64, 1.0,
  0.64, 0.88, 0.45, 0.78, 0.62, 0.32, 0.48, 0.34, 0.22,
];

interface AudioWaveformProps {
  state: AuraCoreState;
  compact?: boolean;
}

export function AudioWaveform({ state, compact = false }: AudioWaveformProps) {
  return (
    <div
      className={`aura-waveform ${compact ? 'compact' : ''}`}
      data-state={state}
      aria-hidden="true"
    >
      {BAR_WEIGHTS.map((w, i) => (
        <span
          key={i}
          className="wave-bar"
          style={{
            height: `${Math.round(w * 100)}%`,
            animationDelay: `${(i * 55) % 600}ms`,
          }}
        />
      ))}
    </div>
  );
}
