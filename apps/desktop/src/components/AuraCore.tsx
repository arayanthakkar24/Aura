import { useEffect, useRef } from 'react';
import './AuraCore.css';

export type AuraCoreState =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'processing'
  | 'speaking'
  | 'error'
  | 'offline';

interface AuraCoreProps {
  state: AuraCoreState;
  size?: number;
  particles?: boolean;
  label?: string;
}

const OUTER_TICKS = Array.from({ length: 72 }, (_, i) => i * 5);

interface SpherePoint {
  bx: number;
  by: number;
  bz: number;
  phase: number;
  size: number;
  violet: boolean;
}

function createFibonacciSphere(count: number): SpherePoint[] {
  const pts: SpherePoint[] = [];
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / Math.max(1, count - 1)) * 2;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = goldenAngle * i;
    pts.push({
      bx: Math.cos(theta) * radius,
      by: y,
      bz: Math.sin(theta) * radius,
      phase: i * 0.37,
      size: i % 9 === 0 ? 2.1 : i % 3 === 0 ? 1.45 : 1.0,
      violet: i % 5 === 0,
    });
  }
  return pts;
}

/**
 * Dimensional holographic AI Core:
 * - 3D projected Fibonacci-sphere neural particle cloud on HTML5 Canvas
 * - 4 counter-rotating SVG precision telemetry rings
 * - Volumetric inner energy nucleus + acoustic ripple waves
 * Lightweight for integrated AMD Radeon graphics; honors prefers-reduced-motion.
 */
export function AuraCore({
  state,
  size = 380,
  particles = true,
  label,
}: AuraCoreProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!particles || typeof window === 'undefined') return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReduced =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cx = size / 2;
    const cy = size / 2;
    const baseRadius = size * 0.295;
    const count = size >= 260 ? 220 : size >= 150 ? 120 : 72;
    const points = createFibonacciSphere(count);

    const primaryRgb =
      state === 'error'
        ? '251, 113, 133'
        : state === 'offline'
          ? '100, 116, 139'
          : state === 'speaking'
            ? '45, 212, 191'
            : state === 'listening'
              ? '34, 211, 238'
              : '56, 189, 248';
    const secondaryRgb =
      state === 'error'
        ? '244, 63, 94'
        : state === 'offline'
          ? '71, 85, 105'
          : '139, 92, 246';

    const rotSpeed =
      state === 'thinking' || state === 'processing'
        ? 0.015
        : state === 'listening' || state === 'speaking'
          ? 0.009
          : state === 'error'
            ? 0.0018
            : state === 'offline'
              ? 0.0005
              : 0.0042;

    const rippleAmp =
      state === 'speaking'
        ? 0.14
        : state === 'listening'
          ? 0.11
          : state === 'thinking' || state === 'processing'
            ? 0.09
            : state === 'idle'
              ? 0.032
              : 0.0;

    const contract = state === 'thinking' ? 0.86 : state === 'processing' ? 0.91 : 1.0;

    let angleY = 0.4;
    let angleX = 0.28;
    let t = 0;
    let rafId = 0;

    const renderFrame = () => {
      ctx.clearRect(0, 0, size, size);
      const cosY = Math.cos(angleY);
      const sinY = Math.sin(angleY);
      const cosX = Math.cos(angleX);
      const sinX = Math.sin(angleX);

      // Draw subtle neural links for near-front nodes on larger cores
      const drawLinks = size >= 240 && state !== 'offline';
      const projected: Array<{ x: number; y: number; z: number; size: number; violet: boolean }> = [];

      for (const p of points) {
        const wave = 1 + rippleAmp * Math.sin(t * 2.4 + p.phase + p.by * 3.1);
        const r = baseRadius * contract * wave;
        const x0 = p.bx * r;
        const y0 = p.by * r;
        const z0 = p.bz * r;

        // Rotate Y then X
        const x1 = x0 * cosY - z0 * sinY;
        const z1 = x0 * sinY + z0 * cosY;
        const y2 = y0 * cosX - z1 * sinX;
        const z2 = y0 * sinX + z1 * cosX;

        const fov = size * 1.45;
        const persp = fov / (fov + z2 + r);
        projected.push({
          x: cx + x1 * persp,
          y: cy + y2 * persp,
          z: z2 / Math.max(1, r),
          size: p.size * persp,
          violet: p.violet,
        });
      }

      if (drawLinks) {
        ctx.lineWidth = 0.6;
        const limit = state === 'thinking' || state === 'processing' ? 95 : 55;
        for (let i = 0; i < Math.min(limit, projected.length); i++) {
          const a = projected[i];
          if (a.z > 0.3) continue;
          const b = projected[(i * 7 + 13) % projected.length];
          if (b.z > 0.3) continue;
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const dist2 = dx * dx + dy * dy;
          if (dist2 < size * size * 0.018) {
            ctx.strokeStyle = `rgba(${primaryRgb}, 0.14)`;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }

      for (const p of projected) {
        const depthAlpha = Math.max(0.12, Math.min(0.95, 0.56 - p.z * 0.42));
        const rgb = p.violet ? secondaryRgb : primaryRgb;
        ctx.fillStyle = `rgba(${rgb}, ${depthAlpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, Math.max(0.55, p.size), 0, Math.PI * 2);
        ctx.fill();
      }

      if (!prefersReduced && state !== 'offline') {
        angleY += rotSpeed;
        angleX = 0.28 + Math.sin(t * 0.35) * 0.14;
        t += 0.032;
        rafId = window.requestAnimationFrame(renderFrame);
      }
    };

    renderFrame();
    return () => window.cancelAnimationFrame(rafId);
  }, [particles, size, state]);

  return (
    <div
      className="aura-core"
      data-state={state}
      style={{ width: size, height: size }}
      role="img"
      aria-label={label ?? `Aura AI Core — ${state}`}
    >
      <div className="aura-core-ambient" />
      <div className="aura-core-ripple" />
      <div className="aura-core-ripple r2" />

      <svg className="aura-core-rings" viewBox="0 0 400 400" aria-hidden="true">
        {/* Ring A: Outer precision telemetry scale */}
        <g className="ring-a">
          <circle cx="200" cy="200" r="188" fill="none" stroke="var(--core-ring-a)" strokeOpacity="0.22" strokeWidth="1" />
          <circle
            cx="200"
            cy="200"
            r="178"
            fill="none"
            stroke="var(--core-ring-a)"
            strokeWidth="1.8"
            strokeDasharray="64 20 18 14 110 26 22 18"
            strokeLinecap="round"
          />
          {OUTER_TICKS.map((deg) => {
            const major = deg % 90 === 0;
            const mid = deg % 30 === 0;
            return (
              <line
                key={deg}
                x1="200"
                y1={major ? 8 : mid ? 12 : 16}
                x2="200"
                y2={major ? 22 : mid ? 20 : 19}
                stroke="var(--core-ring-a)"
                strokeOpacity={major ? 0.92 : mid ? 0.56 : 0.25}
                strokeWidth={major ? 2 : 1}
                transform={`rotate(${deg} 200 200)`}
              />
            );
          })}
        </g>

        {/* Ring B: Counter-rotating orbital violet/cyan arcs */}
        <g className="ring-b">
          <circle
            cx="200"
            cy="200"
            r="154"
            fill="none"
            stroke="var(--core-ring-b)"
            strokeWidth="2.2"
            strokeDasharray="78 36 28 24 96 42"
            strokeLinecap="round"
          />
          <circle cx="200" cy="46" r="4" fill="var(--core-highlight)" />
          <circle cx="354" cy="200" r="3" fill="var(--core-primary)" />
          <circle cx="92" cy="308" r="2.6" fill="var(--core-ring-b)" />
        </g>

        {/* Ring C: Segmented iris arcs */}
        <g className="ring-c">
          <circle
            cx="200"
            cy="200"
            r="130"
            fill="none"
            stroke="var(--core-highlight)"
            strokeOpacity="0.34"
            strokeWidth="1.1"
            strokeDasharray="4 7"
          />
          <path d="M 200 66 A 134 134 0 0 1 312 126" fill="none" stroke="var(--core-highlight)" strokeWidth="2.4" strokeLinecap="round" />
          <path d="M 200 334 A 134 134 0 0 1 88 274" fill="none" stroke="var(--core-primary)" strokeWidth="2.2" strokeLinecap="round" />
        </g>

        {/* Ring D: Tight inner stabilizer */}
        <g className="ring-d">
          <circle
            cx="200"
            cy="200"
            r="102"
            fill="none"
            stroke="var(--core-ring-a)"
            strokeOpacity="0.48"
            strokeWidth="1.2"
            strokeDasharray="24 18 8 18"
          />
        </g>
      </svg>

      {particles && <canvas ref={canvasRef} className="aura-core-cloud" />}
      <div className="aura-core-nucleus" />
    </div>
  );
}
