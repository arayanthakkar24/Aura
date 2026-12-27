interface AuraLogoProps {
  size?: number;
}

export function AuraLogo({ size = 28 }: AuraLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <radialGradient id="auraOrbBg" cx="42%" cy="38%" r="60%">
          <stop offset="0%" stopColor="#e0f2fe" />
          <stop offset="48%" stopColor="#38bdf8" />
          <stop offset="100%" stopColor="#4f46e5" />
        </radialGradient>
        <radialGradient id="auraOrbGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.48" />
          <stop offset="100%" stopColor="#4f46e5" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="#0b1024" />
      <circle cx="32" cy="32" r="26" fill="url(#auraOrbGlow)" />
      <circle cx="32" cy="32" r="20" stroke="#a5b4fc" strokeOpacity="0.45" strokeWidth="1.5" />
      <circle cx="32" cy="32" r="15" fill="url(#auraOrbBg)" />
      <ellipse cx="27" cy="25.5" rx="4.5" ry="3.2" fill="#ffffff" fillOpacity="0.78" />
    </svg>
  );
}
